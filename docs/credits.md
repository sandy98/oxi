# Credits & Acknowledgements

**Oxi** stands on the shoulders of clear thinking and generous open-source writing. We gratefully acknowledge the authors whose ideas and implementations directly shaped Oxi and its predecessor, **TinA**.

---

## Pure-Python ASGI & WebSocket Foundations — Eduardo Vieyra

**TinA** (Oxi's direct predecessor) was born out of the idea of creating a pure-Python, standard-library-only ASGI server. That idea was heavily influenced by the wonderful concepts and remarkable implementation exposed by **[Eduardo Vieyra](https://github.com/eduardovra)** in his two-part series:

- [Writing a Python Web Server From Scratch — Part 1: HTTP](https://eduardovra.github.io/writing-a-python-web-server-from-scratch-part-1-http/)
- [Writing a Python Web Server From Scratch — Part 2: WebSocket](https://eduardovra.github.io/writing-a-python-web-server-from-scratch-part-2-websocket/)

Those foundations still live at the heart of Oxi's zero-dependency Python engine, HTTP parser, and RFC 6455 WebSocket support.

---

## `TemplateLight` Engine — Ned Batchelder

Oxi's built-in, zero-dependency **`TemplateLight`** template engine (`oxi/tina/template.py`) — compiling templates into fast Python code with variables, dot-notation, filters, loops, conditionals, includes, and `{#extends}` / `{#block}` inheritance — was inspired by **[Ned Batchelder](https://nedbatchelder.com/)**'s classic *Templite* architecture:

- [A Template Engine — *500 Lines or Less* (Architecture of Open Source Applications)](https://aosabook.org/en/500L/a-template-engine.html)

---

## Lineage & Tribute

Oxi builds on the lessons of **Bicchiere** (2022, single-file WSGI + WebSockets) and **TinA** (ASGI + SSE + `TemplateLight`), distilled into a polyglot C++23 / Julia / Python web server and batteries-included ASGI framework. It is dedicated in loving memory to **Oxi**, a faithful companion whose name lives on in every request this server handles.
