<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Detailed Backend Framework Benchmark

Measured in-process via [`framework_comparison.py`](framework_comparison.py) (`3,000` requests per scenario after warmup, `tracemalloc` active during timed runs, Python 3.12 on macOS arm64):

| Framework | Startup (ms) | Simple GET | Path+Query GET | JSON POST + Validation | 2-Middleware GET | Async 200-Conc | Peak Mem (KB) |
|---|---:|---|---|---|---|---:|---:|
| **Aether (ASGI + DI)** | **0.18** | **18,116 req/s** (p50 53.2µs, p99 106.0µs) | **11,046 req/s** (p50 77.7µs, p99 175.0µs) | **11,321 req/s** (p50 84.5µs, p99 146.7µs) | **10,607 req/s** (p50 89.2µs, p99 180.1µs) | **84,764 req/s** | 75.2 |
| **FastAPI (ASGI)** | 12.18 | 7,294 req/s (p50 132.0µs, p99 233.6µs) | 5,890 req/s (p50 163.6µs, p99 300.1µs) | 5,187 req/s (p50 172.4µs, p99 567.6µs) | 1,151 req/s (p50 809.2µs, p99 1421.5µs) | 38,648 req/s | 82.2 |
| **Flask (WSGI)** | 1.77 | 8,045 req/s (p50 116.0µs, p99 252.8µs) | 5,875 req/s (p50 157.6µs, p99 333.0µs) | 6,463 req/s (p50 146.5µs, p99 290.8µs) | 7,206 req/s (p50 127.9µs, p99 313.7µs) | n/a (WSGI) | 195.4 |
| **Django (WSGI)** | 0.64 | 7,910 req/s (p50 120.4µs, p99 242.9µs) | 6,332 req/s (p50 149.4µs, p99 308.5µs) | 6,447 req/s (p50 142.0µs, p99 419.8µs) | 7,257 req/s (p50 123.0µs, p99 377.7µs) | n/a (WSGI) | **73.0** |

## Scenarios Measured

1. **Cold Startup (`ms`)**: App instantiation, route/OpenAPI compilation, and lifecycle bootstrap.
2. **Simple GET (`GET /items/ping`)**: Minimal JSON response throughput and p50/p99 latency.
3. **Path + Query GET (`GET /items/42?suffix=bench`)**: Integer path coercion + query string parsing.
4. **JSON POST + Validation (`POST /items`)**: JSON decoding + typed schema validation (`@dataclass` in Aether, Pydantic `BaseModel` in FastAPI, `json.loads` in Flask/Django).
5. **2-Middleware GET**: Request ID + security headers middleware pipeline overhead.
6. **Async 200-Concurrency**: `200` concurrent `GET /items/ping` coroutines via `asyncio.gather` (ASGI only).
7. **Peak Memory (`KB`)**: `tracemalloc` peak allocation during the `3,000`-request JSON POST validation loop.

> FastAPI, Flask, and Django were installed temporarily for measurement and uninstalled immediately afterward so Aether remains dependency-light.
