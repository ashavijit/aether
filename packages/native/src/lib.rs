// Copyright (c) 2026 Aether contributors.
// Version: 0.1.0

mod response;
mod router;
mod server;
mod worker;

use pyo3::prelude::*;

use crate::router::NativeRouter;
use crate::server::NativeHttpServer;
use crate::worker::NativeReplySender;

#[pymodule]
fn _aether_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<NativeRouter>()?;
    m.add_class::<NativeReplySender>()?;
    m.add_class::<NativeHttpServer>()?;
    Ok(())
}
