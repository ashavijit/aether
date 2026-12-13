// Copyright (c) 2026 Aether contributors.
// Version: 0.1.0

use std::collections::HashMap;

use bytes::Bytes;
use hyper::header::HeaderValue;
use hyper::Method;
use matchit::Router as MatchitRouter;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;

#[derive(Clone)]
pub struct StaticEntry {
    pub status: u16,
    pub body: Bytes,
    pub content_type: HeaderValue,
}

#[derive(Clone, Copy)]
pub struct DynamicRouteMeta {
    pub route_id: usize,
    pub needs_query: bool,
    pub needs_headers: bool,
    pub needs_body: bool,
}

#[inline]
pub fn static_method_str(method: &Method) -> Option<&'static str> {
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
