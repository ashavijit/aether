<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Plan: Accelerating Aether HTTP & Core Runtime with Rust (`aether-native`)

> **Goal:** Make Aether the fastest Nest-style backend framework in Python by offloading socket I/O, HTTP/1.1 & HTTP/2 parsing, radix routing, edge middleware, and JSON validation to an optional Rust extension (`aether-native` via `PyO3` + `maturin`), while keeping 100% pure-Python fallback compatibility.

---

## 1. Why Rust Helps (Where Python & ASGI Lose Time)

Current pure-Python ASGI serving (e.g., Aether + Uvicorn/asyncio) spends most of its CPU and heap allocations **outside** user business logic:

| Bottleneck Layer | Current Python / ASGI Cost | How Rust Eliminates It |
|---|---|---|
| **Socket I/O & Event Loop** | Python `asyncio` selectors + `uvloop` callback wrappers | `tokio` multi-threaded work-stealing runtime running **without the GIL** |
| **HTTP/1.1 & HTTP/2 Parsing** | Per-header Python strings/bytes, `scope` dicts, `receive()` / `send()` closures | `hyper` 1.x zero-copy byte-slice parsing; zero `scope` dict allocations |
| **Route Matching** | Linear `re.Pattern.fullmatch()` scan over routes | `matchit` radix-tree router (`O(path_len)`, zero regex) |
| **Edge Middleware** | Python coroutine chain for CORS, ETag, gzip, static files, rate limits | Rust `tower` / `tower-http` middleware executed **before** acquiring the GIL |
| **JSON Parse & Schema Validation** | `stdlib json` + Python recursion in `ValidationPipe` | `serde_json` / `sonic-rs` + compiled Rust field schema validator |
| **Static Files & Response Cache** | Python `Path.read_bytes()` + Python `dict` cache | Rust `tokio::fs` + `sendfile` / in-memory `DashMap` served with **0 Python calls** |

---

## 2. Target Architecture (`aether[native]`)

Aether preserves its exact decorator/DI developer experience (`@Module`, `@Controller`, `@Get`, `@Injectable`, `ASGIAdapter`). When `aether-native` is installed, `aether start --engine native` boots the Rust HTTP engine and passes only the **compiled route table** from Python to Rust at startup:

```mermaid
flowchart LR
    Client["HTTP / WebSocket Client"] --> Tokio["Rust Tokio + Hyper 1.x"]
    Tokio --> EdgeMW["Rust Edge Middleware (CORS, SecurityHeaders, RateLimit, Gzip, ETag)"]
    EdgeMW --> StaticCache{"Static / Cached / Health?"}
    StaticCache -- "Hit (Zero-GIL)" --> Client
    StaticCache -- "Route Match (matchit)" --> PyBridge["PyO3 + pyo3-async-runtimes"]
    PyBridge --> Controller["Python Aether DI Controller / Guards / Pipes"]
    Controller --> PyBridge
    PyBridge --> Tokio
```

### Key Architectural Principle: One GIL Crossing Per Request
Instead of crossing the Python/C boundary multiple times per request (`scope` creation → `receive()` → `send(start)` → `send(body)`), Rust:
1. Parses the entire HTTP request, checks rate limits / CORS / CSRF / ETag, and matches the route + path parameters **entirely in Rust with the GIL released**.
2. Acquires the GIL **once** to pass a lightweight `NativeRequest` (`PyObject` backed by Rust structs — lazy header/JSON accessors) to the Python handler, or skips Python completely for cached/static/health responses.
3. Releases the GIL immediately while writing compressed/chunked bytes back to the socket.

---

## 3. Recommended Rust Crate Stack

| Responsibility | Crate | Role in `aether-native` |
|---|---|---|
| Python FFI | `pyo3` (`0.23+`) + `pyo3-async-runtimes` | Zero-copy Python bindings + Tokio ↔ `asyncio` bridge |
| Async Runtime & Sockets | `tokio` (`full`) | Multi-threaded I/O, `SO_REUSEPORT`, graceful `SIGTERM` drain |
| HTTP/1.1 & HTTP/2 | `hyper` (`1.x`) + `http-body-util` | Spec-compliant HTTP parsing, keep-alive, streaming, SSE |
| Radix Routing | `matchit` | Sub-microsecond URL parameter extraction |
| JSON & Validation | `serde`, `serde_json` (or `sonic-rs`) | SIMD-accelerated JSON parsing/serialization |
| Compression & Edge MW | `flate2` / `tower-http` / `sha2` | Native gzip, ETag hashing, CORS, security headers |
| Rate Limiting & Cache | `dashmap` | Lock-free concurrent token-bucket rate limiter & TTL cache |
| WebSockets | `tokio-tungstenite` | Native WS handshake, frame parsing, and room broadcast fan-out |
| Build & Distribution | `maturin` | Builds manylinux / macOS arm64 / Windows wheels for `aether-native` |

---

## 4. Phased Implementation Plan

### Phase 1 — Pure-Python Direct Dispatch & Radix Router (Prerequisite)
*Zero Rust required yet; prepares Aether's internal interfaces.*
1. Replace linear `Router.match()` with a static `dict[(method, path), Route]` + segment-trie matcher in `packages/http/src/aether_http/routing/`.
2. Add `ASGIAdapter._dispatch_direct(method, path, query, headers, body)` so internal callers don't allocate ASGI `scope`/`receive`/`send`.
3. Pre-compute route execution flags (`has_guards`, `has_interceptors`, `has_pipes`, `has_filters`) at startup.

### Phase 2 — `packages/native/` Rust Crate (`aether-native`)
1. Initialize `packages/native/Cargo.toml` + `pyproject.toml` (`build-backend = "maturin"`), keeping it an **optional extra** (`aether[native]`).
2. Implement `NativeServer` in Rust (`tokio` + `hyper` + `matchit`):
   - Accepts compiled routes (`method`, `path`, `handler_id`, `status_code`, `static_headers`) from Python at startup.
   - Handles HTTP/1.1 keep-alive & HTTP/2 multiplexing in Rust.
   - Calls Python route dispatcher via `PyO3` only on matched dynamic routes (returning `404`/`405` directly from Rust!).
3. Wire `aether start --engine native` in `packages/cli/src/aether_cli/commands/server.py` with automatic fallback to `uvicorn` if `aether-native` is not installed.

### Phase 3 — Offload Edge Middleware, Static Files & WebSockets to Rust
1. **Static Files & `FileResponse`:** Serve `StaticFilesMiddleware` roots directly via Rust `tokio::fs` + MIME lookup + `ETag` / `304 Not Modified` without touching Python.
2. **Edge Middleware Pipeline:** Mirror Aether's `CORSMiddleware`, `SecurityHeadersMiddleware`, `CompressionMiddleware` (gzip), `ETagMiddleware`, `RequestIdMiddleware`, and `RateLimitGuard` token buckets in Rust when configured on `ASGIAdapter`.
3. **Response Cache (`CacheInterceptor`):** Store cached GET payloads in a Rust `DashMap` so cache hits never acquire the GIL.
4. **WebSocket Room Fan-out:** Move `WebSocketRoomManager.broadcast()` into Rust (`tokio::sync::broadcast`) so fanning out frames to 10,000 connected clients runs in microseconds.

### Phase 4 — Compiled Rust Schema Validator & Release Pipeline
1. Compile Aether `@dataclass` field schemas (name, primitive type, optionality, defaults) at bootstrap into a Rust validator struct (`CompiledSchema`) — validating JSON POST bodies in `serde_json` before constructing Python dataclasses (similar to `pydantic-core`, with **zero `typing.Any`**).
2. Add a `maturin` wheel-build matrix job to `.github/workflows/release.yml` (Linux `x86_64`/`aarch64`, macOS `arm64`, Windows `x64`) so `pip install aether[native]` installs prebuilt wheels with no Rust toolchain required for end users.

---

## 5. Expected Impact & Tradeoffs

| Metric | Pure Python (Current) | Pure Python + Phase 1 | Rust `aether-native` (Phases 2–4) |
|---|---|---|---|
| **HTTP + Middleware RPS (over wire)** | ~10k–18k req/s (in-proc) | ~20k–30k req/s (in-proc) | **80k–150k+ req/s** (real TCP keep-alive) |
| **Cached / Static / Health RPS** | ~18k req/s | ~30k req/s | **250k+ req/s** (zero GIL) |
| **JSON POST + Validation** | ~11.3k req/s | ~13k req/s | **40k–70k+ req/s** (`serde_json`) |
| **p99 Tail Latency under Load** | Affected by Python GC & GIL | Reduced allocations | **Sub-millisecond** edge handling |

### Tradeoffs to Keep in Mind
- **Optionality:** `aether` core packages (`aether-core`, `aether-di`, `aether-http`) must remain **100% pure Python** so environments without native wheels (or serverless/Pyodide) continue to work identically.
- **Debugging & Stack Traces:** Keep a `--engine python` / `--engine uvicorn` toggle for local development so Python debuggers work seamlessly, while using `--engine native` in `aether prod` / `aether start`.
- **Behavioral Parity:** Every Rust edge middleware (CORS, RateLimit, ETag, SecurityHeaders) must share the exact same E2E test suite in `tests/e2e/` against both Python and Native backends.
