// Copyright (c) 2026 Aether contributors.
// Version: 0.1.0

use std::collections::HashMap;
use std::net::SocketAddr;
use std::sync::{Arc, Mutex};

use bytes::Bytes;
use http_body_util::{BodyExt, Full};
use hyper::body::Incoming;
use hyper::header::{HeaderName, HeaderValue};
use hyper::service::service_fn;
use hyper::{Method, Request, Response, StatusCode};
use hyper_util::rt::TokioIo;
use matchit::Router as MatchitRouter;
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict, PyList, PyTuple};
use tokio::net::TcpListener;
use tokio::sync::oneshot;

type HeaderPairs = Vec<(Vec<u8>, Vec<u8>)>;
type ResponsePayload = (u16, HeaderPairs, Vec<u8>);

#[inline]
fn static_method_str(method: &Method) -> Option<&'static str> {
    match *method {
        Method::GET => Some("GET"),
        Method::POST => Some("POST"),
        Method::PUT => Some("PUT"),
        Method::PATCH => Some("PATCH"),
        Method::DELETE => Some("DELETE"),
        Method::HEAD => Some("HEAD"),
        Method::OPTIONS => Some("OPTIONS"),
        _ => None,
    }
}

#[pyclass]
pub struct NativeRouter {
    trees: HashMap<String, MatchitRouter<usize>>,
}

#[pymethods]
impl NativeRouter {
    #[new]
    fn new() -> Self {
        Self {
            trees: HashMap::new(),
        }
    }

    fn add_route(&mut self, method: &str, path: &str, route_id: usize) -> PyResult<()> {
        let upper = method.to_ascii_uppercase();
        let tree = self.trees.entry(upper).or_default();
        tree.insert(path, route_id)
            .map_err(|err| PyValueError::new_err(format!("Invalid route {path}: {err}")))?;
        Ok(())
    }

    fn match_route<'py>(
        &self,
        py: Python<'py>,
        method: &str,
        path: &str,
    ) -> PyResult<Option<(usize, Bound<'py, PyDict>)>> {
        let upper = method.to_ascii_uppercase();
        let tree = match self.trees.get(&upper) {
            Some(tree) => tree,
            None if upper == "HEAD" => match self.trees.get("GET") {
                Some(tree) => tree,
                None => return Ok(None),
            },
            None => return Ok(None),
        };
        match tree.at(path) {
            Ok(matched) => {
                let params = PyDict::new(py);
                for (key, value) in matched.params.iter() {
                    params.set_item(key, value)?;
                }
                Ok(Some((*matched.value, params)))
            }
            Err(_) => Ok(None),
        }
    }
}

#[pyclass]
pub struct NativeReplySender {
    tx: Mutex<Option<oneshot::Sender<ResponsePayload>>>,
}

#[pymethods]
impl NativeReplySender {
    fn send(&self, status: u16, headers: HeaderPairs, body: Vec<u8>) -> PyResult<()> {
        let mut guard = self
            .tx
            .lock()
            .map_err(|_| PyRuntimeError::new_err("Reply mutex poisoned"))?;
        if let Some(sender) = guard.take() {
            let _ = sender.send((status, headers, body));
        }
        Ok(())
    }
}

#[derive(Clone)]
struct StaticEntry {
    status: u16,
    body: Bytes,
    content_type: HeaderValue,
}

struct ServerState {
    runtime: tokio::runtime::Runtime,
    shutdown_tx: Option<oneshot::Sender<()>>,
    bound_port: u16,
}

#[pyclass]
pub struct NativeHttpServer {
    static_routes: Arc<HashMap<(String, String), StaticEntry>>,
    dynamic_routes: Arc<HashMap<String, MatchitRouter<usize>>>,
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
        map.insert(
            (method.to_ascii_uppercase(), path.to_string()),
            StaticEntry {
                status,
                body: Bytes::from(body),
                content_type: ct,
            },
        );
        Ok(())
    }

    fn add_dynamic_route(&mut self, method: &str, path: &str, route_id: usize) -> PyResult<()> {
        let map = Arc::get_mut(&mut self.dynamic_routes)
            .ok_or_else(|| PyRuntimeError::new_err("Cannot modify routes after start"))?;
        let tree = map.entry(method.to_ascii_uppercase()).or_default();
        tree.insert(path, route_id)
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
        let mut guard = self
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
        let actual_port = local_addr.port();

        let (shutdown_tx, mut shutdown_rx) = oneshot::channel::<()>();
        let static_routes = Arc::clone(&self.static_routes);
        let dynamic_routes = Arc::clone(&self.dynamic_routes);
        let call_soon = Arc::new(call_soon_threadsafe);
        let dispatch_fn = Arc::new(py_dispatch);

        runtime.spawn(async move {
            loop {
                tokio::select! {
                    _ = &mut shutdown_rx => {
                        break;
                    }
                    accepted = listener.accept() => {
                        let (stream, _) = match accepted {
                            Ok(pair) => pair,
                            Err(_) => continue,
                        };
                        let _ = stream.set_nodelay(true);
                        let io = TokioIo::new(stream);
                        let static_ref = Arc::clone(&static_routes);
                        let dynamic_ref = Arc::clone(&dynamic_routes);
                        let call_soon_ref = Arc::clone(&call_soon);
                        let dispatch_ref = Arc::clone(&dispatch_fn);

                        tokio::spawn(async move {
                            let svc = service_fn(move |req: Request<Incoming>| {
                                let static_inner = Arc::clone(&static_ref);
                                let dynamic_inner = Arc::clone(&dynamic_ref);
                                let call_soon_inner = Arc::clone(&call_soon_ref);
                                let dispatch_inner = Arc::clone(&dispatch_ref);
                                async move {
                                    handle_hyper_request(
                                        req,
                                        static_inner,
                                        dynamic_inner,
                                        call_soon_inner,
                                        dispatch_inner,
                                    )
                                    .await
                                }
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
            bound_port: actual_port,
        });
        Ok(actual_port)
    }

    fn start_sync(&self, host: &str, port: u16, py_sync_dispatch: PyObject) -> PyResult<u16> {
        let mut guard = self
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
        let actual_port = local_addr.port();

        let (shutdown_tx, mut shutdown_rx) = oneshot::channel::<()>();
        let static_routes = Arc::clone(&self.static_routes);
        let dynamic_routes = Arc::clone(&self.dynamic_routes);
        let dispatch_fn = Arc::new(py_sync_dispatch);

        runtime.spawn(async move {
            loop {
                tokio::select! {
                    _ = &mut shutdown_rx => {
                        break;
                    }
                    accepted = listener.accept() => {
                        let (stream, _) = match accepted {
                            Ok(pair) => pair,
                            Err(_) => continue,
                        };
                        let _ = stream.set_nodelay(true);
                        let io = TokioIo::new(stream);
                        let static_ref = Arc::clone(&static_routes);
                        let dynamic_ref = Arc::clone(&dynamic_routes);
                        let dispatch_ref = Arc::clone(&dispatch_fn);

                        tokio::spawn(async move {
                            let svc = service_fn(move |req: Request<Incoming>| {
                                let static_inner = Arc::clone(&static_ref);
                                let dynamic_inner = Arc::clone(&dynamic_ref);
                                let dispatch_inner = Arc::clone(&dispatch_ref);
                                async move {
                                    handle_hyper_request_sync(
                                        req,
                                        static_inner,
                                        dynamic_inner,
                                        dispatch_inner,
                                    )
                                    .await
                                }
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
            });
        }
        Ok(())
    }
}

async fn handle_hyper_request(
    req: Request<Incoming>,
    static_routes: Arc<HashMap<(String, String), StaticEntry>>,
    dynamic_routes: Arc<HashMap<String, MatchitRouter<usize>>>,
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

    if !static_routes.is_empty() {
        if let Some(entry) = static_routes.get(&(method_str.to_string(), path.to_string())) {
            let body = if method_str == "HEAD" {
                Bytes::new()
            } else {
                entry.body.clone()
            };
            let mut resp = Response::new(Full::new(body));
            *resp.status_mut() = StatusCode::from_u16(entry.status).unwrap_or(StatusCode::OK);
            resp.headers_mut()
                .insert(hyper::header::CONTENT_TYPE, entry.content_type.clone());
            return Ok(resp);
        }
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
            let mut resp = Response::new(Full::new(Bytes::from_static(b"Not Found")));
            *resp.status_mut() = status;
            return Ok(resp);
        }
    }

    let (parts, incoming_body) = req.into_parts();
    let path_owned = parts.uri.path();
    let query_bytes = parts.uri.query().unwrap_or("").as_bytes();
    let body_bytes = match incoming_body.collect().await {
        Ok(collected) => collected.to_bytes(),
        Err(_) => {
            let mut resp = Response::new(Full::new(Bytes::from_static(b"Bad Request")));
            *resp.status_mut() = StatusCode::BAD_REQUEST;
            return Ok(resp);
        }
    };

    let (tx, rx) = oneshot::channel::<ResponsePayload>();
    let enqueue_result: PyResult<()> = Python::with_gil(|py| {
        let py_headers = PyList::empty(py);
        for (name, value) in parts.headers.iter() {
            py_headers.append((
                PyBytes::new(py, name.as_str().as_bytes()),
                PyBytes::new(py, value.as_bytes()),
            ))?;
        }
        let sender = Py::new(
            py,
            NativeReplySender {
                tx: Mutex::new(Some(tx)),
            },
        )?;
        let args = PyTuple::new(
            py,
            [
                dispatch_fn.clone_ref(py),
                method_str.into_pyobject(py)?.into_any().unbind(),
                path_owned.into_pyobject(py)?.into_any().unbind(),
                PyBytes::new(py, query_bytes).into_any().unbind(),
                py_headers.into_any().unbind(),
                PyBytes::new(py, &body_bytes).into_any().unbind(),
                sender.into_any(),
            ],
        )?;
        call_soon.call1(py, args)?;
        Ok(())
    });

    if enqueue_result.is_err() {
        let mut resp = Response::new(Full::new(Bytes::from_static(b"Internal Server Error")));
        *resp.status_mut() = StatusCode::INTERNAL_SERVER_ERROR;
        return Ok(resp);
    }

    match rx.await {
        Ok((status, headers, body)) => {
            let mut resp = Response::new(Full::new(Bytes::from(body)));
            *resp.status_mut() =
                StatusCode::from_u16(status).unwrap_or(StatusCode::INTERNAL_SERVER_ERROR);
            for (name, value) in headers {
                if let (Ok(hn), Ok(hv)) = (
                    HeaderName::from_bytes(&name),
                    HeaderValue::from_bytes(&value),
                ) {
                    resp.headers_mut().append(hn, hv);
                }
            }
            Ok(resp)
        }
        Err(_) => {
            let mut resp = Response::new(Full::new(Bytes::from_static(b"Internal Server Error")));
            *resp.status_mut() = StatusCode::INTERNAL_SERVER_ERROR;
            Ok(resp)
        }
    }
}

async fn handle_hyper_request_sync(
    req: Request<Incoming>,
    static_routes: Arc<HashMap<(String, String), StaticEntry>>,
    dynamic_routes: Arc<HashMap<String, MatchitRouter<usize>>>,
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
    let method_owned = method_str.to_string();
    let path_str = req.uri().path();

    if !static_routes.is_empty() {
        if let Some(entry) = static_routes.get(&(method_owned.clone(), path_str.to_string())) {
            let body = if method_str == "HEAD" {
                Bytes::new()
            } else {
                entry.body.clone()
            };
            let mut resp = Response::new(Full::new(body));
            *resp.status_mut() = StatusCode::from_u16(entry.status).unwrap_or(StatusCode::OK);
            resp.headers_mut()
                .insert(hyper::header::CONTENT_TYPE, entry.content_type.clone());
            return Ok(resp);
        }
    }

    if !dynamic_routes.is_empty() {
        let matched_tree = dynamic_routes.get(method_str).or_else(|| {
            if method_str == "HEAD" {
                dynamic_routes.get("GET")
            } else {
                None
            }
        });
        let found = matched_tree
            .and_then(|tree| tree.at(path_str).ok())
            .is_some();
        if !found {
            let path_exists = dynamic_routes
                .values()
                .any(|tree| tree.at(path_str).is_ok());
            let status = if path_exists {
                StatusCode::METHOD_NOT_ALLOWED
            } else {
                StatusCode::NOT_FOUND
            };
            let mut resp = Response::new(Full::new(Bytes::from_static(b"Not Found")));
            *resp.status_mut() = status;
            return Ok(resp);
        }
    }

    let (parts, incoming_body) = req.into_parts();
    let path_owned = parts.uri.path().to_string();
    let query_bytes = parts.uri.query().unwrap_or("").as_bytes().to_vec();
    let body_bytes = match incoming_body.collect().await {
        Ok(collected) => collected.to_bytes(),
        Err(_) => {
            let mut resp = Response::new(Full::new(Bytes::from_static(b"Bad Request")));
            *resp.status_mut() = StatusCode::BAD_REQUEST;
            return Ok(resp);
        }
    };

    let result = tokio::task::spawn_blocking(move || -> PyResult<ResponsePayload> {
        Python::with_gil(|py| {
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
                    method_owned.into_pyobject(py)?.into_any().unbind(),
                    path_owned.into_pyobject(py)?.into_any().unbind(),
                    PyBytes::new(py, &query_bytes).into_any().unbind(),
                    py_headers.into_any().unbind(),
                    PyBytes::new(py, &body_bytes).into_any().unbind(),
                ],
            )?;
            let reply = dispatch_fn.call1(py, args)?;
            reply.extract::<ResponsePayload>(py)
        })
    })
    .await;

    match result {
        Ok(Ok((status, headers, body))) => {
            let mut resp = Response::new(Full::new(Bytes::from(body)));
            *resp.status_mut() =
                StatusCode::from_u16(status).unwrap_or(StatusCode::INTERNAL_SERVER_ERROR);
            for (name, value) in headers {
                if let (Ok(hn), Ok(hv)) = (
                    HeaderName::from_bytes(&name),
                    HeaderValue::from_bytes(&value),
                ) {
                    resp.headers_mut().append(hn, hv);
                }
            }
            Ok(resp)
        }
        _ => {
            let mut resp = Response::new(Full::new(Bytes::from_static(b"Internal Server Error")));
            *resp.status_mut() = StatusCode::INTERNAL_SERVER_ERROR;
            Ok(resp)
        }
    }
}

#[pymodule]
fn _aether_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<NativeRouter>()?;
    m.add_class::<NativeReplySender>()?;
    m.add_class::<NativeHttpServer>()?;
    Ok(())
}
