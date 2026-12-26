# Oxi — Technical Roadmap & TODO

## Strategic Trajectory

Oxi has crossed the threshold from a personal framework into a cohesive, full-stack Python web platform with a clear identity of its own. The **App + Oxi Studio** side (`v1.14.x`) is complete and production-tested; the next phase focuses on **edge/transport maturity**, **multi-engine parity**, **automated CI**, and **packaging polish**.

---

## 1. Server & Transport Roadmap

- [x] **Native TLS (HTTPS)**
  - Terminate TLS natively in OxiServer (Python `ssl.SSLContext` & C++ OpenSSL with `socketpair` ASGI/WSGI bridge) with ALPN negotiation, cert/key config in `config.json`, env vars, and CLI flags (`--ssl-certfile`/`--cert`, `--ssl-keyfile`/`--key`, `--ssl-ca-certs`).
- [x] **HTTP/2 Support**
  - Zero-dependency RFC 9113 HTTP/2 & RFC 7541 HPACK engine (`oxi/http2.py`, including Appendix B Huffman decoding, multiplexed streams, flow control) wired into TLS ALPN (`h2` + `http/1.1`) and `h2c` prior knowledge in both Python and C++/OpenSSL engines.
- [x] **Reverse Proxy**
  - Zero-dependency async HTTP/HTTPS, SSE streaming, and WebSocket reverse proxy (`oxi/proxy.py`: `ReverseProxyApp`, `ProxyRouter` with longest-prefix & round-robin load balancing, `mount_proxy`, `X-Forwarded-*` & RFC 9110 hop-by-hop header hygiene, 502/504 handling).
- [x] **SCGI Support**
  - Zero-dependency async SCGI 1.0 gateway (`oxi/scgi.py`: `SCGIApp`, `mount_scgi`, TCP & Unix domain sockets, round-robin pools, streaming responses, 502/504 handling).
- [x] **FastCGI (FCGI) Support**
  - Zero-dependency async FastCGI 1.0 client (`oxi/fcgi.py`: `FastCGIApp`, `mount_fcgi`, TCP & Unix sockets, PHP-FPM ready, 1/4-byte NV encoding, 64 KiB chunking, streaming `FCGI_STDOUT`, `FCGI_STDERR` logging, 502/504 handling).
- [x] **Multi-Worker Mode & Bounded C++ Thread Pool**
  - `-w` / `--workers N` (`auto`, `OXI_WORKERS`, `config.json`) supervisor using `SO_REUSEPORT` for both C++ and Python engines, plus bounded `OxiThreadPool` (`OXI_CPP_THREADS`) in `oxi/src/server.cpp`.
- [x] **Prometheus Metrics Endpoint**
  - Zero-dependency Prometheus Text Exposition Format 0.0.4 (`oxi/metrics.py`: `Counter`, `Gauge`, `Histogram`, `MetricsRegistry`, `MetricsMiddleware`, `mount_metrics`, optional bearer auth).

---

## 2. Multi-Engine Parity & Conformance

- [x] **Bring `oxi/server.jl` (Julia engine) back to parity** with the C++ and pure-Python engines (`run_julia.py` full CLI/signal forwarding, restored `--worker` + `--worker-sock` IPC with ASGI Lifespan & per-PID Unix sockets, `OXI_WS_BACKEND`, clean child teardown).
- [x] **Shared Engine Conformance Suite**: `tests/test_conformance.py` runs the identical HTTP/1.1 (`GET`/`POST`/`HEAD`/`404`), static `200`/`206` Range streaming, SSE, RFC 6455 WebSocket, CGI, and ASGI Lifespan (`startup`/`shutdown`) matrix against `--python`, `--cpp`, and `--julia` (when available).

---

## 3. Testing, CI & Maintainability

- [x] **In-Repo Automated Test Suite (`tests/`)**: Migrate verification suites (routing, sessions, flashes, templates, auth, models, admin, visualform, studio, scaffolding & `<oxi-password>`) into a tracked `tests/` directory runnable via `python3 -m unittest discover -s tests -v` or `pytest`.
- [x] **GitHub Actions CI**: Run the test suite (Python 3.10–3.12) and strict Sphinx docs build (`sphinx -W`) automatically on every push and pull request (`.github/workflows/ci.yml`).
- [ ] **Gradual Modularization of `oxi/tina/tinapp.py`**: Keep the battle-tested ~3,000-line core stable while extracting/keeping new capabilities modular in `oxi/`.

---

## 4. Packaging Polish

- [x] **Trim / Split Demo Media Assets**: Excluded unused/legacy demo images, the non-portable `cgi-bin/hello` ELF binary, and internal `oxi/tina/{test,testing,code_examples_from_ai}` scratch folders from the PyPI wheel & sdist via `MANIFEST.in` and `pyproject.toml`, deleted `payload.bin` & `index.html.bak`, and added `data/` and `*.sqlite*` to `.gitignore` — cutting the `py3-none-any` wheel from ~6.5 MB down to ~1.6 MB (~75% smaller).
