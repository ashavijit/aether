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

---

## Live TCP HTTP/1.1 Keep-Alive: Pure Python vs Rust (`aether-native`)

Measured over real loopback TCP sockets via [`rust_vs_python_bench.py`](rust_vs_python_bench.py) (`3,000` sequential keep-alive requests + `16` concurrent clients × `100` requests, with `TCP_NODELAY`, zero-alloc static route lookup, in-server `matchit` route-ID matching, batched single-thread GIL worker `start_sync`, and compiled `handle_sync_fast`):

| Engine | Simple GET (1-conn) | JSON POST (1-conn) | 16-Client Conc GET |
|---|---:|---:|---:|
| **Aether Python (`AetherHttpServer`)** | 13,337 req/s (p50 70.2µs, p99 148.9µs) | 12,335 req/s (p50 78.0µs, p99 130.4µs) | 36,816 req/s |
| **Aether Rust Bridge (`async def`)** | 8,260 req/s (p50 98.7µs, p99 375.3µs) | 8,801 req/s (p50 108.4µs, p99 190.7µs) | 20,193 req/s |
| **Aether Rust Sync (Zero-`asyncio`)** | **14,799 req/s** (p50 **64.8µs**, p99 **112.6µs**) | **13,119 req/s** (p50 **73.3µs**, p99 133.5µs) | **48,536 req/s** |
| **Aether Rust Edge (Zero-GIL Static)** | **22,536 req/s** (p50 **43.0µs**, p99 **68.4µs**) | n/a | 45,232 req/s |

- **Dynamic Route Lookup (`/bench/items/42`):** Python Segment-Trie `1,411,848 lookups/s` vs Rust `matchit` **`4,949,678 lookups/s`** (**3.5x faster**).
- **Engineering Insight:** Replacing `spawn_blocking` per-request GIL contention with a batched dedicated GIL worker, pre-compiled `CompiledSyncRoute` handlers (`handle_sync_fast` + `encode_json_bytes`), and Rust `matchit` route-ID dispatch boosts `Aether Rust Sync` concurrency from `25,361` to **`48,536 req/s`** (**+91%**, beating Pure Python `36,816 req/s` by **32%**) while keeping 1-conn GET at **`14,799 req/s`** and JSON POST at **`13,119 req/s`**.
