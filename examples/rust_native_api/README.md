<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Rust Native API Example

Demonstrates an Aether DI + HTTP application served via the optional Rust `aether-native` (`Tokio` + `Hyper` + `Matchit`) engine, with automatic fallback to pure-Python `AetherHttpServer`.

## Run with Aether CLI

```bash
# 1. Build the optional Rust extension (if not already built)
maturin develop --manifest-path packages/native/Cargo.toml --release

# 2. Serve using the Rust Tokio/Hyper engine
aether --config examples/rust_native_api/aether.config.json dev --engine rust
```

## Run Directly

```bash
python -m examples.rust_native_api.main
```

## Endpoints

- `GET /orders?limit=20` — list recorded orders
- `POST /orders` — create an order (`{"sku": "book-1", "quantity": 2}`)
- `GET /orders/{order_id}` — fetch one order by ID
- `GET /docs` — Swagger UI
