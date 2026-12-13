// Copyright (c) 2026 Aether contributors.
// Version: 0.1.0

use std::collections::HashMap;
use std::net::SocketAddr;
use std::sync::mpsc;
use std::sync::{Arc, Mutex};
use std::thread::JoinHandle;

use bytes::Bytes;
use http_body_util::{BodyExt, Full};
use hyper::body::Incoming;
use hyper::header::HeaderValue;
use hyper::service::service_fn;
use hyper::{Request, Response, StatusCode};
use hyper_util::rt::TokioIo;
use matchit::Router as MatchitRouter;
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyList, PyTuple};
use tokio::net::TcpListener;
use tokio::sync::oneshot;

use crate::response::{build_hyper_response, status_text_response, ResponsePayload};
use crate::router::{static_method_str, DynamicRouteMeta, StaticEntry};
use crate::worker::{spawn_gil_worker, NativeReplySender, SyncWorkItem};

struct ServerState {
    runtime: tokio::runtime::Runtime,
    shutdown_tx: Option<oneshot::Sender<()>>,
    worker_handle: Option<JoinHandle<()>>,
    bound_port: u16,
}

#[pyclass]
pub struct NativeHttpServer {
    static_routes: Arc<HashMap<String, HashMap<String, StaticEntry>>>,
    dynamic_routes: Arc<HashMap<String, MatchitRouter<DynamicRouteMeta>>>,
    state: Mutex<Option<ServerState>>,
}

#[pymethods]
impl NativeHttpServer {
    #[new]
    fn new() -> Self {
        Self {
            static_routes: Arc::new(HashMap::new()),
            dynamic_routes: Arc::new(HashMap::new()),
            state: Mutex::new(None),
        }
    }

    fn add_static_route(
        &mut self,
        method: &str,
        path: &str,
        status: u16,
        body: Vec<u8>,
        content_type: &str,
    ) -> PyResult<()> {
        let map = Arc::get_mut(&mut self.static_routes)
            .ok_or_else(|| PyRuntimeError::new_err("Cannot modify routes after start"))?;
        let ct = HeaderValue::from_str(content_type)
            .map_err(|err| PyValueError::new_err(format!("Invalid content-type: {err}")))?;
        let by_path = map.entry(method.to_ascii_uppercase()).or_default();
        by_path.insert(
            path.to_string(),
            StaticEntry {
                status,
                body: Bytes::from(body),
                content_type: ct,
            },
        );
        Ok(())
    }

    #[pyo3(signature = (method, path, route_id, needs_query=true, needs_headers=true, needs_body=true))]
    fn add_dynamic_route(
        &mut self,
        method: &str,
        path: &str,
        route_id: usize,
        needs_query: bool,
        needs_headers: bool,
        needs_body: bool,
    ) -> PyResult<()> {
        let map = Arc::get_mut(&mut self.dynamic_routes)
            .ok_or_else(|| PyRuntimeError::new_err("Cannot modify routes after start"))?;
        let tree = map.entry(method.to_ascii_uppercase()).or_default();
        tree.insert(
            path,
            DynamicRouteMeta {
                route_id,
                needs_query,
                needs_headers,
                needs_body,
            },
        )
        .map_err(|err| PyValueError::new_err(format!("Invalid route {path}: {err}")))?;
        Ok(())
    }

    #[getter]
    fn bound_port(&self) -> PyResult<u16> {
        let guard = self
            .state
            .lock()
            .map_err(|_| PyRuntimeError::new_err("Server mutex poisoned"))?;
        Ok(guard.as_ref().map(|s| s.bound_port).unwrap_or(0))
    }

    fn start(
        &self,
        host: &str,
        port: u16,
        call_soon_threadsafe: PyObject,
        py_dispatch: PyObject,
    ) -> PyResult<u16> {
        let (runtime, listener, actual_port, mut guard) = self.bind_runtime(host, port)?;
        let (shutdown_tx, mut shutdown_rx) = oneshot::channel::<()>();
        let static_routes = Arc::clone(&self.static_routes);
        let dynamic_routes = Arc::clone(&self.dynamic_routes);
        let call_soon = Arc::new(call_soon_threadsafe);
        let dispatch_fn = Arc::new(py_dispatch);

        runtime.spawn(async move {
            loop {
                tokio::select! {
                    _ = &mut shutdown_rx => break,
                    accepted = listener.accept() => {
                        let Ok((stream, _)) = accepted else { continue };
                        let _ = stream.set_nodelay(true);
                        let io = TokioIo::new(stream);
                        let static_ref = Arc::clone(&static_routes);
                        let dynamic_ref = Arc::clone(&dynamic_routes);
                        let call_soon_ref = Arc::clone(&call_soon);
                        let dispatch_ref = Arc::clone(&dispatch_fn);

                        tokio::spawn(async move {
                            let svc = service_fn(move |req: Request<Incoming>| {
                                handle_hyper_request(
                                    req,
                                    Arc::clone(&static_ref),
                                    Arc::clone(&dynamic_ref),
                                    Arc::clone(&call_soon_ref),
                                    Arc::clone(&dispatch_ref),
                                )
                            });
                            let _ = hyper::server::conn::http1::Builder::new()
                                .keep_alive(true)
                                .pipeline_flush(true)
                                .serve_connection(io, svc)
                                .await;
                        });
                    }
                }
            }
        });

        *guard = Some(ServerState {
            runtime,
            shutdown_tx: Some(shutdown_tx),
            worker_handle: None,
            bound_port: actual_port,
        });
        Ok(actual_port)
    }

    fn start_sync(&self, host: &str, port: u16, py_sync_dispatch: PyObject) -> PyResult<u16> {
        let (runtime, listener, actual_port, mut guard) = self.bind_runtime(host, port)?;
        let (shutdown_tx, mut shutdown_rx) = oneshot::channel::<()>();
        let (work_tx, work_rx) = mpsc::channel::<SyncWorkItem>();
        let worker_handle = spawn_gil_worker(work_rx, py_sync_dispatch)?;

        let static_routes = Arc::clone(&self.static_routes);
        let dynamic_routes = Arc::clone(&self.dynamic_routes);

        runtime.spawn(async move {
            loop {
                tokio::select! {
                    _ = &mut shutdown_rx => break,
                    accepted = listener.accept() => {
                        let Ok((stream, _)) = accepted else { continue };
                        let _ = stream.set_nodelay(true);
                        let io = TokioIo::new(stream);
                        let static_ref = Arc::clone(&static_routes);
                        let dynamic_ref = Arc::clone(&dynamic_routes);
                        let tx_ref = work_tx.clone();

                        tokio::spawn(async move {
                            let svc = service_fn(move |req: Request<Incoming>| {
                                handle_hyper_request_sync(
                                    req,
                                    Arc::clone(&static_ref),
                                    Arc::clone(&dynamic_ref),
                                    tx_ref.clone(),
                                )
                            });
                            let _ = hyper::server::conn::http1::Builder::new()
                                .keep_alive(true)
                                .pipeline_flush(true)
                                .serve_connection(io, svc)
                                .await;
                        });
                    }
                }
            }
        });

        *guard = Some(ServerState {
            runtime,
            shutdown_tx: Some(shutdown_tx),
            worker_handle: Some(worker_handle),
            bound_port: actual_port,
        });
        Ok(actual_port)
    }

    fn stop(&self, py: Python<'_>) -> PyResult<()> {
        let taken = {
            let mut guard = self
                .state
                .lock()
                .map_err(|_| PyRuntimeError::new_err("Server mutex poisoned"))?;
            guard.take()
        };
        if let Some(mut state) = taken {
            if let Some(tx) = state.shutdown_tx.take() {
                let _ = tx.send(());
            }
            py.allow_threads(|| {
                state
                    .runtime
                    .shutdown_timeout(std::time::Duration::from_secs(2));
                if let Some(handle) = state.worker_handle.take() {
                    let _ = handle.join();
                }
            });
        }
        Ok(())
    }
}

impl NativeHttpServer {
    fn bind_runtime(
        &self,
        host: &str,
        port: u16,
    ) -> PyResult<(
        tokio::runtime::Runtime,
        TcpListener,
        u16,
        std::sync::MutexGuard<'_, Option<ServerState>>,
    )> {
        let guard = self
            .state
            .lock()
            .map_err(|_| PyRuntimeError::new_err("Server mutex poisoned"))?;
        if guard.is_some() {
            return Err(PyRuntimeError::new_err(
                "NativeHttpServer is already running",
            ));
        }

        let runtime = tokio::runtime::Builder::new_multi_thread()
            .enable_all()
            .build()
            .map_err(|err| PyRuntimeError::new_err(format!("Tokio init failed: {err}")))?;

        let addr_str = format!("{host}:{port}");
        let listener = runtime
            .block_on(TcpListener::bind(&addr_str))
            .map_err(|err| PyRuntimeError::new_err(format!("Bind {addr_str} failed: {err}")))?;
        let local_addr: SocketAddr = listener
            .local_addr()
            .map_err(|err| PyRuntimeError::new_err(format!("local_addr failed: {err}")))?;
        Ok((runtime, listener, local_addr.port(), guard))
    }
}

#[inline]
fn try_static_route(
    static_routes: &HashMap<String, HashMap<String, StaticEntry>>,
    method_str: &str,
    path_str: &str,
) -> Option<Response<Full<Bytes>>> {
    if static_routes.is_empty() {
        return None;
    }
    let entry = static_routes.get(method_str)?.get(path_str)?;
    let body = if method_str == "HEAD" {
        Bytes::new()
    } else {
        entry.body.clone()
    };
    let mut resp = Response::new(Full::new(body));
    *resp.status_mut() = StatusCode::from_u16(entry.status).unwrap_or(StatusCode::OK);
    resp.headers_mut()
        .insert(hyper::header::CONTENT_TYPE, entry.content_type.clone());
    Some(resp)
}

async fn handle_hyper_request(
    req: Request<Incoming>,
    static_routes: Arc<HashMap<String, HashMap<String, StaticEntry>>>,
    dynamic_routes: Arc<HashMap<String, MatchitRouter<DynamicRouteMeta>>>,
    call_soon: Arc<PyObject>,
    dispatch_fn: Arc<PyObject>,
) -> Result<Response<Full<Bytes>>, hyper::Error> {
    let owned_method;
    let method_str: &str = match static_method_str(req.method()) {
        Some(s) => s,
        None => {
            owned_method = req.method().as_str().to_ascii_uppercase();
            &owned_method
        }
    };
    let path = req.uri().path();

    if let Some(resp) = try_static_route(&static_routes, method_str, path) {
        return Ok(resp);
    }

    if !dynamic_routes.is_empty() {
        let matched_tree = dynamic_routes.get(method_str).or_else(|| {
            if method_str == "HEAD" {
                dynamic_routes.get("GET")
            } else {
                None
            }
        });
        let found = matched_tree.and_then(|tree| tree.at(path).ok()).is_some();
        if !found {
            let path_exists = dynamic_routes.values().any(|tree| tree.at(path).is_ok());
            let status = if path_exists {
                StatusCode::METHOD_NOT_ALLOWED
            } else {
                StatusCode::NOT_FOUND
            };
            return Ok(status_text_response(status, b"Not Found"));
        }
    }

    let (parts, incoming_body) = req.into_parts();
    let method_owned = method_str.to_string();
    let path_owned = parts.uri.path().to_string();
    let query_bytes = parts.uri.query().unwrap_or("").as_bytes().to_vec();
    let body_bytes = match incoming_body.collect().await {
        Ok(collected) => collected.to_bytes(),
        Err(_) => {
            return Ok(status_text_response(
                StatusCode::BAD_REQUEST,
                b"Bad Request",
            ))
        }
    };

    let (tx, rx) = oneshot::channel::<ResponsePayload>();
    let enqueue_result = Python::with_gil(|py| -> PyResult<()> {
        let sender = Py::new(
            py,
            NativeReplySender {
                tx: Mutex::new(Some(tx)),
            },
        )?;
        let py_headers = PyList::empty(py);
        for (name, value) in parts.headers.iter() {
            py_headers.append((
                PyBytes::new(py, name.as_str().as_bytes()),
                PyBytes::new(py, value.as_bytes()),
            ))?;
        }
        let args = PyTuple::new(
            py,
            [
                dispatch_fn.clone_ref(py),
                method_owned.into_pyobject(py)?.into_any().unbind(),
                path_owned.into_pyobject(py)?.into_any().unbind(),
                PyBytes::new(py, &query_bytes).into_any().unbind(),
                py_headers.into_any().unbind(),
                PyBytes::new(py, &body_bytes).into_any().unbind(),
                sender.into_any(),
            ],
        )?;
        call_soon.call1(py, args)?;
        Ok(())
    });

    if enqueue_result.is_err() {
        return Ok(status_text_response(
            StatusCode::INTERNAL_SERVER_ERROR,
            b"Internal Server Error",
        ));
    }

    match rx.await {
        Ok((status, headers, body)) => Ok(build_hyper_response(status, headers, body)),
        Err(_) => Ok(status_text_response(
            StatusCode::INTERNAL_SERVER_ERROR,
            b"Internal Server Error",
        )),
    }
}

async fn handle_hyper_request_sync(
    req: Request<Incoming>,
    static_routes: Arc<HashMap<String, HashMap<String, StaticEntry>>>,
    dynamic_routes: Arc<HashMap<String, MatchitRouter<DynamicRouteMeta>>>,
    work_tx: mpsc::Sender<SyncWorkItem>,
) -> Result<Response<Full<Bytes>>, hyper::Error> {
    let owned_method;
    let method_str: &str = match static_method_str(req.method()) {
        Some(s) => s,
        None => {
            owned_method = req.method().as_str().to_ascii_uppercase();
            &owned_method
        }
    };
    let path_str = req.uri().path();

    if let Some(resp) = try_static_route(&static_routes, method_str, path_str) {
        return Ok(resp);
    }

    let mut matched_meta: Option<DynamicRouteMeta> = None;
    let mut path_params: Vec<(String, String)> = Vec::new();
    if !dynamic_routes.is_empty() {
        let matched_tree = dynamic_routes.get(method_str).or_else(|| {
            if method_str == "HEAD" {
                dynamic_routes.get("GET")
            } else {
                None
            }
        });
        if let Some(matched) = matched_tree.and_then(|tree| tree.at(path_str).ok()) {
            matched_meta = Some(*matched.value);
            if !matched.params.is_empty() {
                path_params.reserve(matched.params.len());
                for (k, v) in matched.params.iter() {
                    path_params.push((k.to_string(), v.to_string()));
                }
            }
        } else {
            let path_exists = dynamic_routes
                .values()
                .any(|tree| tree.at(path_str).is_ok());
            let status = if path_exists {
                StatusCode::METHOD_NOT_ALLOWED
            } else {
                StatusCode::NOT_FOUND
            };
            return Ok(status_text_response(status, b"Not Found"));
        }
    }

    let method_owned = method_str.to_string();
    let needs_query = matched_meta.map(|m| m.needs_query).unwrap_or(true);
    let needs_headers = matched_meta.map(|m| m.needs_headers).unwrap_or(true);
    let needs_body = matched_meta.map(|m| m.needs_body).unwrap_or(true);
    let (parts, incoming_body) = req.into_parts();
    let path_owned = if matched_meta.is_some() {
        String::new()
    } else {
        parts.uri.path().to_string()
    };
    let query_opt = if needs_query {
        parts.uri.query().map(|q| q.as_bytes().to_vec())
    } else {
        None
    };
    let headers_opt = if needs_headers {
        let mut hdrs = Vec::with_capacity(parts.headers.len());
        for (name, value) in parts.headers.iter() {
            hdrs.push((name.as_str().as_bytes().to_vec(), value.as_bytes().to_vec()));
        }
        Some(hdrs)
    } else {
        None
    };
    let body_opt = if needs_body {
        match incoming_body.collect().await {
            Ok(collected) => Some(collected.to_bytes()),
            Err(_) => {
                return Ok(status_text_response(
                    StatusCode::BAD_REQUEST,
                    b"Bad Request",
                ))
            }
        }
    } else {
        None
    };

    let (reply_tx, reply_rx) = oneshot::channel::<ResponsePayload>();
    let work_item = SyncWorkItem {
        route_id: matched_meta.map(|m| m.route_id),
        method: method_owned,
        path: path_owned,
        path_params,
        query: query_opt,
        headers: headers_opt,
        body: body_opt,
        reply_tx,
    };

    if work_tx.send(work_item).is_err() {
        return Ok(status_text_response(
            StatusCode::INTERNAL_SERVER_ERROR,
            b"Internal Server Error",
        ));
    }

    match reply_rx.await {
        Ok((status, headers, body)) => Ok(build_hyper_response(status, headers, body)),
        Err(_) => Ok(status_text_response(
            StatusCode::INTERNAL_SERVER_ERROR,
            b"Internal Server Error",
        )),
    }
}
