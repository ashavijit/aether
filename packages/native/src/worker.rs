// Copyright (c) 2026 Aether contributors.
// Version: 0.1.0

use std::sync::mpsc;
use std::sync::Mutex;
use std::thread::JoinHandle;

use bytes::Bytes;
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict, PyList, PyTuple};
use tokio::sync::oneshot;

use crate::response::{HeaderPairs, ResponsePayload, JSON_CT_BYTES};

#[pyclass]
pub struct NativeReplySender {
    pub tx: Mutex<Option<oneshot::Sender<ResponsePayload>>>,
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

pub struct SyncWorkItem {
    pub route_id: Option<usize>,
    pub method: String,
    pub path: String,
    pub path_params: Vec<(String, String)>,
    pub query: Option<Vec<u8>>,
    pub headers: Option<HeaderPairs>,
    pub body: Option<Bytes>,
    pub reply_tx: oneshot::Sender<ResponsePayload>,
}

pub fn spawn_gil_worker(
    work_rx: mpsc::Receiver<SyncWorkItem>,
    py_sync_dispatch: PyObject,
) -> PyResult<JoinHandle<()>> {
    std::thread::Builder::new()
        .name("aether-gil-worker".into())
        .spawn(move || {
            while let Ok(first) = work_rx.recv() {
                Python::with_gil(|py| {
                    dispatch_sync_item(py, &py_sync_dispatch, first);
                    while let Ok(next) = work_rx.try_recv() {
                        dispatch_sync_item(py, &py_sync_dispatch, next);
                    }
                });
            }
        })
        .map_err(|err| PyRuntimeError::new_err(format!("Worker thread failed: {err}")))
}

#[inline]
fn dispatch_sync_item(py: Python<'_>, dispatch_fn: &PyObject, item: SyncWorkItem) {
    let outcome: PyResult<ResponsePayload> = (|| {
        let route_obj = match item.route_id {
            Some(rid) => rid.into_pyobject(py)?.into_any().unbind(),
            None => py.None(),
        };
        let params_obj = if item.path_params.is_empty() {
            py.None()
        } else {
            let d = PyDict::new(py);
            for (k, v) in item.path_params {
                d.set_item(k, v)?;
            }
            d.into_any().unbind()
        };
        let query_obj = match item.query {
            Some(q) if !q.is_empty() => PyBytes::new(py, &q).into_any().unbind(),
            _ => py.None(),
        };
        let headers_obj = match item.headers {
            Some(hdrs) if !hdrs.is_empty() => {
                let py_headers = PyList::empty(py);
                for (name, value) in hdrs {
                    py_headers.append((PyBytes::new(py, &name), PyBytes::new(py, &value)))?;
                }
                py_headers.into_any().unbind()
            }
            _ => py.None(),
        };
        let body_obj = match item.body {
            Some(b) if !b.is_empty() => PyBytes::new(py, &b).into_any().unbind(),
            _ => py.None(),
        };
        let args = PyTuple::new(
            py,
            [
                route_obj,
                item.method.into_pyobject(py)?.into_any().unbind(),
                item.path.into_pyobject(py)?.into_any().unbind(),
                params_obj,
                query_obj,
                headers_obj,
                body_obj,
            ],
        )?;
        let reply = dispatch_fn.call1(py, args)?;
        reply.extract::<ResponsePayload>(py)
    })();

    let payload = outcome.unwrap_or_else(|_| {
        (
            500,
            vec![(b"content-type".to_vec(), JSON_CT_BYTES.to_vec())],
            b"{\"detail\":\"Internal Server Error\"}".to_vec(),
        )
    });
    let _ = item.reply_tx.send(payload);
}
