<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Detailed Backend Framework Benchmark

Measured in-process via [`framework_comparison.py`](framework_comparison.py) (`3,000` requests per scenario after warmup, `tracemalloc` active during timed runs, Python 3.12 on macOS arm64):

| Framework | Startup (ms) | Simple GET | Path+Query GET | JSON POST + Validation | 2-Middleware GET | Async 200-Conc | Peak Mem (KB) |
|---|---:|---|---|---|---|---:|---:|
| **Aether (ASGI + DI)** | **0.17** | **14,008 req/s** (p50 65.0µs, p99 166.5µs) | **8,652 req/s** (p50 105.6µs, p99 292.4µs) | 4,015 req/s (p50 235.5µs, p99 406.2µs) | **9,692 req/s** (p50 97.9µs, p99 188.2µs) | **57,116 req/s** | 370.1 |
| **FastAPI (ASGI)** | 14.53 | 7,244 req/s (p50 133.0µs, p99 226.9µs) | 5,898 req/s (p50 159.5µs, p99 489.3µs) | 5,834 req/s (p50 167.5µs, p99 237.3µs) | 1,182 req/s (p50 798.3µs, p99 1634.3µs) | 35,875 req/s | 107.5 |
| **Flask (WSGI)** | 1.55 | 7,892 req/s (p50 115.2µs, p99 243.8µs) | 5,953 req/s (p50 160.2µs, p99 257.2µs) | 6,656 req/s (p50 144.4µs, p99 244.5µs) | 7,481 req/s (p50 124.1µs, p99 388.4µs) | n/a (WSGI) | 223.0 |
| **Django (WSGI)** | 0.59 | 8,211 req/s (p50 119.5µs, p99 176.4µs) | 6,733 req/s (p50 144.7µs, p99 234.3µs) | **6,862 req/s** (p50 136.4µs, p99 278.3µs) | 7,972 req/s (p50 121.0µs, p99 213.3µs) | n/a (WSGI) | **98.3** |

## Scenarios Measured

1. **Cold Startup (`ms`)**: App instantiation, route/OpenAPI compilation, and lifecycle bootstrap.
2. **Simple GET (`GET /items/ping`)**: Minimal JSON response throughput and p50/p99 latency.
3. **Path + Query GET (`GET /items/42?suffix=bench`)**: Integer path coercion + query string parsing.
4. **JSON POST + Validation (`POST /items`)**: JSON decoding + typed schema validation (`@dataclass` in Aether, Pydantic `BaseModel` in FastAPI, `json.loads` in Flask/Django).
5. **2-Middleware GET**: Request ID + security headers middleware pipeline overhead.
6. **Async 200-Concurrency**: `200` concurrent `GET /items/ping` coroutines via `asyncio.gather` (ASGI only).
7. **Peak Memory (`KB`)**: `tracemalloc` peak allocation during the `3,000`-request JSON POST validation loop.

> FastAPI `0.168.0`, Flask `3.1.3`, and Django `6.1.4` were installed temporarily for measurement and uninstalled immediately afterward so Aether remains dependency-light.
