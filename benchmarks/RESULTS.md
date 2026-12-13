<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Framework Benchmark Results

Measured in-process via [`framework_comparison.py`](framework_comparison.py) (`5,000` requests to `GET /items/42?suffix=bench` after warmup on Python 3.12, macOS arm64):

| Framework | Startup (ms) | Throughput (req/s) |
|---|---:|---:|
| Aether (ASGI + DI) | 0.18 | 57,261 |
| FastAPI (ASGI) | 12.19 | 30,308 |
| Flask (WSGI) | 1.28 | 26,998 |
| Django (WSGI) | 0.68 | 29,085 |

> Note: In-process ASGI/WSGI harness measures framework routing, parameter coercion, and JSON serialization overhead without TCP socket or Uvicorn event-loop framing overhead. FastAPI `0.168.0`, Flask `3.1.3`, and Django `6.1.4` were installed temporarily for measurement and uninstalled immediately afterward.
