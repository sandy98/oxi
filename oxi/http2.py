# -*- coding: utf-8 -*-
"""Zero-dependency RFC 9113 HTTP/2 & RFC 7541 HPACK engine for OxiServer.

Supports both:

* **h2** — HTTP/2 over TLS negotiated via ALPN (``alpn_protocols=("h2", "http/1.1")``)
* **h2c** — HTTP/2 over cleartext TCP via prior knowledge (client preface
  ``PRI * HTTP/2.0\\r\\n\\r\\nSM\\r\\n\\r\\n``)

Implements full RFC 7541 HPACK header decompression (including the complete
Appendix A static table, dynamic table with FIFO eviction, and Appendix B
canonical Huffman decoding), multiplexed streams on a single connection,
flow-control ``WINDOW_UPDATE`` frames, ``SETTINGS``/``PING``/``RST_STREAM``/
``GOAWAY``/``CONTINUATION`` handling, and direct ASGI 3.0 & WSGI dispatch.
"""

from __future__ import annotations

import asyncio
import struct
from typing import Any, Callable, Iterable
from urllib.parse import unquote

HTTP2_PREFACE = b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n"

# RFC 9113 Frame Types
FRAME_DATA = 0x0
FRAME_HEADERS = 0x1
FRAME_PRIORITY = 0x2
FRAME_RST_STREAM = 0x3
FRAME_SETTINGS = 0x4
FRAME_PUSH_PROMISE = 0x5
FRAME_PING = 0x6
FRAME_GOAWAY = 0x7
FRAME_WINDOW_UPDATE = 0x8
FRAME_CONTINUATION = 0x9

# RFC 9113 Frame Flags
FLAG_ACK = 0x1
FLAG_END_STREAM = 0x1
FLAG_END_HEADERS = 0x4
FLAG_PADDED = 0x8
FLAG_PRIORITY = 0x20

# RFC 9113 Settings Identifiers
SETTINGS_HEADER_TABLE_SIZE = 0x1
SETTINGS_ENABLE_PUSH = 0x2
SETTINGS_MAX_CONCURRENT_STREAMS = 0x3
SETTINGS_INITIAL_WINDOW_SIZE = 0x4
SETTINGS_MAX_FRAME_SIZE = 0x5
SETTINGS_MAX_HEADER_LIST_SIZE = 0x6

# RFC 9113 Error Codes
ERR_NO_ERROR = 0x0
ERR_PROTOCOL_ERROR = 0x1
ERR_INTERNAL_ERROR = 0x2
ERR_FLOW_CONTROL_ERROR = 0x3
ERR_FRAME_SIZE_ERROR = 0x6
ERR_CANCEL = 0x8

# Hop-by-hop headers forbidden in HTTP/2 responses (RFC 9113 §8.2.2)
_FORBIDDEN_H2_HEADERS = frozenset({
    b"connection",
    b"keep-alive",
    b"proxy-connection",
    b"transfer-encoding",
    b"upgrade",
})

# ---------------------------------------------------------------------------
# RFC 7541 Appendix A: Static Table (1-indexed)
# ---------------------------------------------------------------------------

_STATIC_TABLE: tuple[tuple[bytes, bytes], ...] = (
    (b"", b""),  # 0 (unused)
    (b":authority", b""),
    (b":method", b"GET"),
    (b":method", b"POST"),
    (b":path", b"/"),
    (b":path", b"/index.html"),
    (b":scheme", b"http"),
    (b":scheme", b"https"),
    (b":status", b"200"),
    (b":status", b"204"),
    (b":status", b"206"),
    (b":status", b"304"),
    (b":status", b"400"),
    (b":status", b"404"),
    (b":status", b"500"),
    (b"accept-charset", b""),
    (b"accept-encoding", b"gzip, deflate"),
    (b"accept-language", b""),
    (b"accept-ranges", b""),
    (b"accept", b""),
    (b"access-control-allow-origin", b""),
    (b"age", b""),
    (b"allow", b""),
    (b"authorization", b""),
    (b"cache-control", b""),
    (b"content-disposition", b""),
    (b"content-encoding", b""),
    (b"content-language", b""),
    (b"content-length", b""),
    (b"content-location", b""),
    (b"content-range", b""),
    (b"content-type", b""),
    (b"cookie", b""),
    (b"date", b""),
    (b"etag", b""),
    (b"expect", b""),
    (b"expires", b""),
    (b"from", b""),
    (b"host", b""),
    (b"if-match", b""),
    (b"if-modified-since", b""),
    (b"if-none-match", b""),
    (b"if-range", b""),
    (b"if-unmodified-since", b""),
    (b"last-modified", b""),
    (b"link", b""),
    (b"location", b""),
    (b"max-forwards", b""),
    (b"proxy-authenticate", b""),
    (b"proxy-authorization", b""),
    (b"range", b""),
    (b"referer", b""),
    (b"refresh", b""),
    (b"retry-after", b""),
    (b"server", b""),
    (b"set-cookie", b""),
    (b"strict-transport-security", b""),
    (b"transfer-encoding", b""),
    (b"user-agent", b""),
    (b"vary", b""),
    (b"via", b""),
    (b"www-authenticate", b""),
)

_STATIC_EXACT: dict[tuple[bytes, bytes], int] = {}
_STATIC_NAMES: dict[bytes, int] = {}
for _i in range(1, len(_STATIC_TABLE)):
    _k, _v = _STATIC_TABLE[_i]
    _STATIC_EXACT.setdefault((_k, _v), _i)
    _STATIC_NAMES.setdefault(_k, _i)

# ---------------------------------------------------------------------------
# RFC 7541 Appendix B: Canonical Huffman Table (symbols 0..255 + EOS 256)
# ---------------------------------------------------------------------------

_HUFFMAN_CODES: tuple[tuple[int, int], ...] = (
    (0x1FF8, 13), (0x7FFFFD8, 23), (0xFFFFFE2, 28), (0xFFFFFE3, 28),
    (0xFFFFFE4, 28), (0xFFFFFE5, 28), (0xFFFFFE6, 28), (0xFFFFFE7, 28),
    (0xFFFFFE8, 28), (0xFFFFEA, 24), (0x3FFFFFFC, 30), (0xFFFFFE9, 28),
    (0xFFFFFEA, 28), (0x3FFFFFFD, 30), (0xFFFFFEB, 28), (0xFFFFFEC, 28),
    (0xFFFFFED, 28), (0xFFFFFEE, 28), (0xFFFFFEF, 28), (0xFFFFFF0, 28),
    (0xFFFFFF1, 28), (0xFFFFFF2, 28), (0x3FFFFFFE, 30), (0xFFFFFF3, 28),
    (0xFFFFFF4, 28), (0xFFFFFF5, 28), (0xFFFFFF6, 28), (0xFFFFFF7, 28),
    (0xFFFFFF8, 28), (0xFFFFFF9, 28), (0xFFFFFFA, 28), (0xFFFFFFB, 28),
    (0x14, 6), (0x3F8, 10), (0x3F9, 10), (0xFFA, 12),
    (0x1FF9, 13), (0x15, 6), (0xF8, 8), (0x7FA, 11),
    (0x3FA, 10), (0x3FB, 10), (0xF9, 8), (0x7FB, 11),
    (0xFA, 8), (0x16, 6), (0x17, 6), (0x18, 6),
    (0x0, 5), (0x1, 5), (0x2, 5), (0x19, 6),
    (0x1A, 6), (0x1B, 6), (0x1C, 6), (0x1D, 6),
    (0x1E, 6), (0x1F, 6), (0x5C, 7), (0xFB, 8),
    (0x7FFC, 15), (0x20, 6), (0xFFB, 12), (0x3FC, 10),
    (0x1FFA, 13), (0x21, 6), (0x5D, 7), (0x5E, 7),
    (0x5F, 7), (0x60, 7), (0x61, 7), (0x62, 7),
    (0x63, 7), (0x64, 7), (0x65, 7), (0x66, 7),
    (0x67, 7), (0x68, 7), (0x69, 7), (0x6A, 7),
    (0x6B, 7), (0x6C, 7), (0x6D, 7), (0x6E, 7),
    (0x6F, 7), (0x70, 7), (0x71, 7), (0x72, 7),
    (0xFC, 8), (0x73, 7), (0xFD, 8), (0x1FFB, 13),
    (0x7FFF0, 19), (0x1FFC, 13), (0x3FFC, 14), (0x22, 6),
    (0x7FFD, 15), (0x3, 5), (0x23, 6), (0x4, 5),
    (0x24, 6), (0x5, 5), (0x25, 6), (0x26, 6),
    (0x27, 6), (0x6, 5), (0x74, 7), (0x75, 7),
    (0x28, 6), (0x29, 6), (0x2A, 6), (0x7, 5),
    (0x2B, 6), (0x76, 7), (0x2C, 6), (0x8, 5),
    (0x9, 5), (0x2D, 6), (0x77, 7), (0x78, 7),
    (0x79, 7), (0x7A, 7), (0x7B, 7), (0x7FFE, 15),
    (0x7FC, 11), (0x3FFD, 14), (0x1FFD, 13), (0xFFFFFFC, 28),
    (0xFFFE6, 20), (0x3FFFFD2, 22), (0xFFFE7, 20), (0xFFFE8, 20),
    (0x3FFFFD3, 22), (0x3FFFFD4, 22), (0x3FFFFD5, 22), (0x7FFFFD9, 23),
    (0x3FFFFD6, 22), (0x7FFFFDA, 23), (0x7FFFFDB, 23), (0x7FFFFDC, 23),
    (0x7FFFFDD, 23), (0x7FFFFDE, 23), (0xFFFFEB, 24), (0x7FFFFDF, 23),
    (0xFFFFEC, 24), (0xFFFFED, 24), (0x3FFFFD7, 22), (0x7FFFFE0, 23),
    (0xFFFFEE, 24), (0x7FFFFE1, 23), (0x7FFFFE2, 23), (0x7FFFFE3, 23),
    (0x7FFFFE4, 23), (0x1FFFDC, 21), (0x3FFFFD8, 22), (0x7FFFFE5, 23),
    (0x3FFFFD9, 22), (0x7FFFFE6, 23), (0x7FFFFE7, 23), (0xFFFFEF, 24),
    (0x3FFFFDA, 22), (0x1FFFDD, 21), (0xFFFE9, 20), (0x3FFFFDB, 22),
    (0x3FFFFDC, 22), (0x7FFFFE8, 23), (0x7FFFFE9, 23), (0x1FFFDE, 21),
    (0x7FFFFEA, 23), (0x3FFFFDD, 22), (0x3FFFFDE, 22), (0xFFFFF0, 24),
    (0x1FFFDF, 21), (0x3FFFFDF, 22), (0x7FFFFEB, 23), (0x7FFFFEC, 23),
    (0x1FFFE0, 21), (0x1FFFE1, 21), (0x3FFFFE0, 22), (0x1FFFE2, 21),
    (0x7FFFFED, 23), (0x3FFFFE1, 22), (0x7FFFFEE, 23), (0x7FFFFEF, 23),
    (0xFFFEA, 20), (0x3FFFFE2, 22), (0x3FFFFE3, 22), (0x3FFFFE4, 22),
    (0x7FFFFF0, 23), (0x3FFFFE5, 22), (0x3FFFFE6, 22), (0x7FFFFF1, 23),
    (0x3FFFFE0, 26), (0x3FFFFE1, 26), (0xFFFEB, 20), (0x7FFF1, 19),
    (0x3FFFFE7, 22), (0x7FFFFF2, 23), (0x3FFFFE8, 22), (0x1FFFFEC, 25),
    (0x3FFFFE2, 26), (0x3FFFFE3, 26), (0x3FFFFE4, 26), (0x7FFFFDE, 27),
    (0x7FFFFDF, 27), (0x3FFFFE5, 26), (0xFFFFF1, 24), (0x1FFFFED, 25),
    (0x7FFF2, 19), (0x1FFFE3, 21), (0x3FFFFE6, 26), (0x7FFFFE0, 27),
    (0x7FFFFE1, 27), (0x3FFFFE7, 26), (0x7FFFFE2, 27), (0xFFFFF2, 24),
    (0x1FFFE4, 21), (0x1FFFE5, 21), (0x3FFFFE8, 26), (0x3FFFFE9, 26),
    (0xFFFFFFD, 28), (0x7FFFFE3, 27), (0x7FFFFE4, 27), (0x7FFFFE5, 27),
    (0xFFFEC, 20), (0xFFFFF3, 24), (0xFFFED, 20), (0x1FFFE6, 21),
    (0x3FFFFE9, 22), (0x1FFFE7, 21), (0x1FFFE8, 21), (0x7FFFF3, 23),
    (0x3FFFFEA, 22), (0x3FFFFEB, 22), (0x1FFFFEE, 25), (0x1FFFFEF, 25),
    (0xFFFFF4, 24), (0xFFFFF5, 24), (0x3FFFFEA, 26), (0x7FFFFF4, 23),
    (0x3FFFFEB, 26), (0x7FFFFE6, 27), (0x3FFFFEC, 26), (0x3FFFFED, 26),
    (0x7FFFFE7, 27), (0x7FFFFE8, 27), (0x7FFFFE9, 27), (0x7FFFFEA, 27),
    (0x7FFFFEB, 27), (0xFFFFFFE, 28), (0x7FFFFEC, 27), (0x7FFFFED, 27),
    (0x7FFFFEE, 27), (0x7FFFFEF, 27), (0x7FFFFF0, 27), (0x3FFFFEE, 26),
    (0x3FFFFFFF, 30),  # 256: EOS
)


def _build_huffman_trie() -> list[Any]:
    # Node format: [left_child, right_child, symbol_or_None]
    root: list[Any] = [None, None, None]
    for sym, (code, nbits) in enumerate(_HUFFMAN_CODES):
        node = root
        for shift in range(nbits - 1, -1, -1):
            bit = (code >> shift) & 1
            if node[bit] is None:
                node[bit] = [None, None, None]
            node = node[bit]
        node[2] = sym
    return root


_HUFFMAN_TRIE = _build_huffman_trie()


def huffman_decode(data: bytes) -> bytes:
    """Decode an RFC 7541 Appendix B Huffman-encoded byte string."""
    out = bytearray()
    node = _HUFFMAN_TRIE
    bits_since_sym = 0
    all_ones_padding = True

    for byte in data:
        for shift in range(7, -1, -1):
            bit = (byte >> shift) & 1
            if bit == 0:
                all_ones_padding = False
            nxt = node[bit]
            if nxt is None:
                raise ValueError("Invalid HPACK Huffman sequence")
            node = nxt
            bits_since_sym += 1
            sym = node[2]
            if sym is not None:
                if sym == 256:
                    raise ValueError("HPACK Huffman EOS encountered in data")
                out.append(sym)
                node = _HUFFMAN_TRIE
                bits_since_sym = 0
                all_ones_padding = True

    if bits_since_sym > 7 or (bits_since_sym > 0 and not all_ones_padding):
        raise ValueError("Invalid HPACK Huffman padding")
    return bytes(out)


# ---------------------------------------------------------------------------
# RFC 7541 HPACK Integer / String / Header Block Codec
# ---------------------------------------------------------------------------

def _decode_int(data: bytes, pos: int, prefix_bits: int) -> tuple[int, int]:
    if pos >= len(data):
        raise ValueError("Truncated HPACK integer")
    mask = (1 << prefix_bits) - 1
    value = data[pos] & mask
    pos += 1
    if value < mask:
        return value, pos
    m = 0
    while True:
        if pos >= len(data):
            raise ValueError("Truncated HPACK multi-byte integer")
        b = data[pos]
        pos += 1
        value += (b & 0x7F) << m
        m += 7
        if not (b & 0x80):
            return value, pos
        if m > 28:
            raise ValueError("HPACK integer overflow")


def _encode_int(value: int, prefix_bits: int, first_byte_mask: int = 0) -> bytes:
    max_prefix = (1 << prefix_bits) - 1
    if value < max_prefix:
        return bytes([first_byte_mask | value])
    out = bytearray([first_byte_mask | max_prefix])
    value -= max_prefix
    while value >= 128:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _decode_str(data: bytes, pos: int) -> tuple[bytes, int]:
    if pos >= len(data):
        raise ValueError("Truncated HPACK string")
    huffman = bool(data[pos] & 0x80)
    length, pos = _decode_int(data, pos, 7)
    end = pos + length
    if end > len(data):
        raise ValueError("Truncated HPACK string payload")
    raw = data[pos:end]
    return (huffman_decode(raw) if huffman else raw), end


def _encode_str(val: bytes) -> bytes:
    return _encode_int(len(val), 7, 0x00) + val


class HPACKDecoder:
    """Stateful RFC 7541 HPACK header block decoder."""

    def __init__(self, max_table_size: int = 4096) -> None:
        self.max_table_size = max_table_size
        self.dynamic_table: list[tuple[bytes, bytes]] = []
        self.current_size = 0

    def _entry_size(self, name: bytes, value: bytes) -> int:
        return len(name) + len(value) + 32

    def _evict(self) -> None:
        while self.current_size > self.max_table_size and self.dynamic_table:
            k, v = self.dynamic_table.pop()
            self.current_size -= self._entry_size(k, v)

    def _add(self, name: bytes, value: bytes) -> None:
        sz = self._entry_size(name, value)
        if sz > self.max_table_size:
            self.dynamic_table.clear()
            self.current_size = 0
            return
        self.dynamic_table.insert(0, (name, value))
        self.current_size += sz
        self._evict()

    def _get(self, index: int) -> tuple[bytes, bytes]:
        if index <= 0:
            raise ValueError(f"Invalid HPACK table index: {index}")
        if index < len(_STATIC_TABLE):
            return _STATIC_TABLE[index]
        dyn_idx = index - len(_STATIC_TABLE)
        if dyn_idx >= len(self.dynamic_table):
            raise ValueError(f"HPACK dynamic index out of range: {index}")
        return self.dynamic_table[dyn_idx]

    def decode(self, block: bytes) -> list[tuple[bytes, bytes]]:
        headers: list[tuple[bytes, bytes]] = []
        pos = 0
        n = len(block)
        while pos < n:
            b = block[pos]
            if b & 0x80:
                # Indexed Header Field (1xxxxxxx)
                idx, pos = _decode_int(block, pos, 7)
                headers.append(self._get(idx))
            elif b & 0x40:
                # Literal Header Field with Incremental Indexing (01xxxxxx)
                idx, pos = _decode_int(block, pos, 6)
                if idx == 0:
                    name, pos = _decode_str(block, pos)
                else:
                    name = self._get(idx)[0]
                value, pos = _decode_str(block, pos)
                self._add(name, value)
                headers.append((name, value))
            elif b & 0x20:
                # Dynamic Table Size Update (001xxxxx)
                new_size, pos = _decode_int(block, pos, 5)
                self.max_table_size = new_size
                self._evict()
            else:
                # Literal Header Field without Indexing (0000xxxx) or Never Indexed (0001xxxx)
                idx, pos = _decode_int(block, pos, 4)
                if idx == 0:
                    name, pos = _decode_str(block, pos)
                else:
                    name = self._get(idx)[0]
                value, pos = _decode_str(block, pos)
                headers.append((name, value))
        return headers


class HPACKEncoder:
    """RFC 7541 HPACK encoder using static table indexing + literal fields."""

    def encode(self, headers: Iterable[tuple[bytes, bytes]]) -> bytes:
        out = bytearray()
        for raw_name, raw_val in headers:
            name = raw_name.lower()
            val = raw_val
            exact = _STATIC_EXACT.get((name, val))
            if exact is not None:
                out.extend(_encode_int(exact, 7, 0x80))
                continue
            name_idx = _STATIC_NAMES.get(name)
            if name_idx is not None:
                out.extend(_encode_int(name_idx, 4, 0x00))
                out.extend(_encode_str(val))
            else:
                out.append(0x00)
                out.extend(_encode_str(name))
                out.extend(_encode_str(val))
        return bytes(out)


# ---------------------------------------------------------------------------
# RFC 9113 Frame Serialization
# ---------------------------------------------------------------------------

def build_frame(frame_type: int, flags: int, stream_id: int, payload: bytes = b"") -> bytes:
    """Serialize a single RFC 9113 HTTP/2 frame."""
    length = len(payload)
    header = bytes([
        (length >> 16) & 0xFF,
        (length >> 8) & 0xFF,
        length & 0xFF,
        frame_type & 0xFF,
        flags & 0xFF,
    ]) + struct.pack("!I", stream_id & 0x7FFFFFFF)
    return header + payload


def build_settings_frame(settings: dict[int, int] | None = None, *, ack: bool = False) -> bytes:
    if ack:
        return build_frame(FRAME_SETTINGS, FLAG_ACK, 0, b"")
    payload = b"".join(struct.pack("!HI", k, v) for k, v in (settings or {}).items())
    return build_frame(FRAME_SETTINGS, 0, 0, payload)


# ---------------------------------------------------------------------------
# HTTP/2 Connection & Multiplexed ASGI/WSGI Stream Runner
# ---------------------------------------------------------------------------

class _H2Stream:
    def __init__(self, stream_id: int) -> None:
        self.stream_id = stream_id
        self.receive_q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.task: asyncio.Task[Any] | None = None
        self.closed_remote = False
        self.closed_local = False


class HTTP2Connection:
    """Manages one multiplexed RFC 9113 HTTP/2 connection over ``asyncio`` streams."""

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        app: Any,
        *,
        scheme: str = "https",
        server_version: str = "1.16.0",
        wsgi_adapter: Callable[..., Any] | None = None,
        is_wsgi_fn: Callable[[Any], bool] | None = None,
    ) -> None:
        self.reader = reader
        self.writer = writer
        self.app = app
        self.scheme = scheme
        self.server_version = server_version
        self.wsgi_adapter = wsgi_adapter
        self.is_wsgi_fn = is_wsgi_fn

        self.decoder = HPACKDecoder()
        self.encoder = HPACKEncoder()
        self.streams: dict[int, _H2Stream] = {}
        self.peer_max_frame_size = 16384
        self.write_lock = asyncio.Lock()
        self.last_stream_id = 0
        self.closed = False

    async def _send_raw(self, data: bytes) -> None:
        async with self.write_lock:
            if self.closed:
                return
            self.writer.write(data)
            await self.writer.drain()

    async def _send_frame(self, frame_type: int, flags: int, stream_id: int, payload: bytes = b"") -> None:
        await self._send_raw(build_frame(frame_type, flags, stream_id, payload))

    async def _send_goaway(self, error_code: int = ERR_NO_ERROR) -> None:
        payload = struct.pack("!II", self.last_stream_id & 0x7FFFFFFF, error_code)
        try:
            await self._send_frame(FRAME_GOAWAY, 0, 0, payload)
        except Exception:
            pass

    def _build_scope(self, stream_id: int, headers: list[tuple[bytes, bytes]]) -> dict[str, Any]:
        method = "GET"
        raw_target = "/"
        scheme = self.scheme
        authority = b""
        regular_headers: list[tuple[bytes, bytes]] = []

        for k, v in headers:
            kl = k.lower()
            if kl == b":method":
                method = v.decode("latin-1")
            elif kl == b":path":
                raw_target = v.decode("latin-1")
            elif kl == b":scheme":
                scheme = v.decode("latin-1")
            elif kl == b":authority":
                authority = v
            elif not kl.startswith(b":"):
                regular_headers.append((kl, v))

        if authority and not any(k == b"host" for k, _ in regular_headers):
            regular_headers.insert(0, (b"host", authority))

        raw_path = raw_target
        query_string = b""
        if "?" in raw_target:
            raw_path, qs = raw_target.split("?", 1)
            query_string = qs.encode("latin-1")

        peer = self.writer.get_extra_info("peername")
        if not isinstance(peer, (tuple, list)) or len(peer) < 2:
            peer = ("127.0.0.1", 0)
        sock = self.writer.get_extra_info("sockname")
        if not isinstance(sock, (tuple, list)) or len(sock) < 2:
            sock = ("127.0.0.1", 443 if scheme == "https" else 80)

        return {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "2",
            "method": method,
            "scheme": scheme,
            "path": unquote(raw_path),
            "raw_path": raw_path.encode("latin-1"),
            "query_string": query_string,
            "root_path": "",
            "headers": regular_headers,
            "client": (str(peer[0]), int(peer[1]) if peer[1] else 0),
            "server": (str(sock[0]), int(sock[1]) if sock[1] else 0),
            "server_version": self.server_version,
            "server_name": f"OxiServer/{self.server_version}",
            "_h2_stream_id": stream_id,
        }

    async def _run_stream(self, stream: _H2Stream, headers: list[tuple[bytes, bytes]]) -> None:
        scope = self._build_scope(stream.stream_id, headers)
        response_started = False

        async def receive() -> dict[str, Any]:
            return await stream.receive_q.get()

        async def send(event: dict[str, Any]) -> None:
            nonlocal response_started
            if self.closed or stream.closed_local:
                return
            etype = event.get("type")
            if etype == "http.response.start":
                response_started = True
                status = int(event.get("status", 200))
                h2_headers: list[tuple[bytes, bytes]] = [(b":status", str(status).encode("ascii"))]
                for k, v in event.get("headers", []):
                    kb = k.lower() if isinstance(k, (bytes, bytearray)) else str(k).lower().encode("latin-1")
                    vb = bytes(v) if isinstance(v, (bytes, bytearray)) else str(v).encode("latin-1")
                    if kb in _FORBIDDEN_H2_HEADERS or kb.startswith(b":"):
                        continue
                    h2_headers.append((kb, vb))
                encoded = self.encoder.encode(h2_headers)
                # Send HEADERS (split into CONTINUATION if larger than peer_max_frame_size)
                max_sz = self.peer_max_frame_size
                if len(encoded) <= max_sz:
                    await self._send_frame(FRAME_HEADERS, FLAG_END_HEADERS, stream.stream_id, encoded)
                else:
                    first = encoded[:max_sz]
                    rest = encoded[max_sz:]
                    await self._send_frame(FRAME_HEADERS, 0, stream.stream_id, first)
                    while rest:
                        chunk = rest[:max_sz]
                        rest = rest[max_sz:]
                        fl = FLAG_END_HEADERS if not rest else 0
                        await self._send_frame(FRAME_CONTINUATION, fl, stream.stream_id, chunk)

            elif etype == "http.response.body":
                body = event.get("body", b"") or b""
                if isinstance(body, str):
                    body = body.encode("utf-8")
                more_body = bool(event.get("more_body", False))
                max_sz = self.peer_max_frame_size

                if not body:
                    if not more_body:
                        stream.closed_local = True
                        await self._send_frame(FRAME_DATA, FLAG_END_STREAM, stream.stream_id, b"")
                    return

                offset = 0
                total = len(body)
                while offset < total:
                    chunk = body[offset:offset + max_sz]
                    offset += len(chunk)
                    is_last = (offset >= total) and not more_body
                    fl = FLAG_END_STREAM if is_last else 0
                    if is_last:
                        stream.closed_local = True
                    await self._send_frame(FRAME_DATA, fl, stream.stream_id, chunk)

        try:
            if self.is_wsgi_fn is not None and self.wsgi_adapter is not None and self.is_wsgi_fn(self.app):
                await self.wsgi_adapter(self.app, scope, receive, send)
            else:
                await self.app(scope, receive, send)
            if response_started and not stream.closed_local:
                stream.closed_local = True
                await self._send_frame(FRAME_DATA, FLAG_END_STREAM, stream.stream_id, b"")
        except asyncio.CancelledError:
            raise
        except Exception:
            if not response_started and not self.closed:
                try:
                    err_hdrs = self.encoder.encode([
                        (b":status", b"500"),
                        (b"content-type", b"text/plain; charset=utf-8"),
                    ])
                    await self._send_frame(FRAME_HEADERS, FLAG_END_HEADERS, stream.stream_id, err_hdrs)
                    stream.closed_local = True
                    await self._send_frame(FRAME_DATA, FLAG_END_STREAM, stream.stream_id, b"Internal Server Error")
                except Exception:
                    pass
        finally:
            self.streams.pop(stream.stream_id, None)

    async def _read_frame(self) -> tuple[int, int, int, bytes] | None:
        try:
            hdr = await self.reader.readexactly(9)
        except (asyncio.IncompleteReadError, ConnectionError, OSError):
            return None
        length = (hdr[0] << 16) | (hdr[1] << 8) | hdr[2]
        frame_type = hdr[3]
        flags = hdr[4]
        stream_id = struct.unpack("!I", hdr[5:9])[0] & 0x7FFFFFFF
        if length > 0:
            try:
                payload = await self.reader.readexactly(length)
            except (asyncio.IncompleteReadError, ConnectionError, OSError):
                return None
        else:
            payload = b""
        return frame_type, flags, stream_id, payload

    async def run(self, *, initial_bytes: bytes = b"") -> None:
        """Run the HTTP/2 connection loop until client disconnect or GOAWAY."""
        try:
            # 1. Verify 24-byte HTTP/2 client connection preface
            if len(initial_bytes) >= len(HTTP2_PREFACE):
                preface = initial_bytes[:len(HTTP2_PREFACE)]
            else:
                need = len(HTTP2_PREFACE) - len(initial_bytes)
                rest = await self.reader.readexactly(need)
                preface = initial_bytes + rest
            if preface != HTTP2_PREFACE:
                await self._send_goaway(ERR_PROTOCOL_ERROR)
                return

            # 2. Send server SETTINGS
            await self._send_raw(build_settings_frame({
                SETTINGS_MAX_CONCURRENT_STREAMS: 128,
                SETTINGS_INITIAL_WINDOW_SIZE: 65535,
                SETTINGS_MAX_FRAME_SIZE: 16384,
            }))

            # 3. Main frame dispatch loop
            while not self.closed:
                frame = await self._read_frame()
                if frame is None:
                    break
                ftype, flags, sid, payload = frame

                if ftype == FRAME_SETTINGS:
                    if not (flags & FLAG_ACK):
                        for off in range(0, len(payload) - (len(payload) % 6), 6):
                            ident, val = struct.unpack("!HI", payload[off:off + 6])
                            if ident == SETTINGS_MAX_FRAME_SIZE and 16384 <= val <= 16777215:
                                self.peer_max_frame_size = val
                        await self._send_raw(build_settings_frame(ack=True))

                elif ftype == FRAME_PING:
                    if not (flags & FLAG_ACK) and len(payload) == 8:
                        await self._send_frame(FRAME_PING, FLAG_ACK, 0, payload)

                elif ftype == FRAME_HEADERS:
                    if sid == 0:
                        await self._send_goaway(ERR_PROTOCOL_ERROR)
                        break
                    pos = 0
                    pad_len = 0
                    if flags & FLAG_PADDED:
                        pad_len = payload[0]
                        pos += 1
                    if flags & FLAG_PRIORITY:
                        pos += 5
                    end = len(payload) - pad_len
                    if end < pos:
                        await self._send_goaway(ERR_PROTOCOL_ERROR)
                        break
                    header_block = bytearray(payload[pos:end])
                    end_stream = bool(flags & FLAG_END_STREAM)
                    end_headers = bool(flags & FLAG_END_HEADERS)

                    while not end_headers:
                        cont = await self._read_frame()
                        if cont is None or cont[0] != FRAME_CONTINUATION or cont[2] != sid:
                            await self._send_goaway(ERR_PROTOCOL_ERROR)
                            return
                        header_block.extend(cont[3])
                        end_headers = bool(cont[1] & FLAG_END_HEADERS)

                    try:
                        decoded_headers = self.decoder.decode(bytes(header_block))
                    except ValueError:
                        await self._send_goaway(ERR_PROTOCOL_ERROR)
                        break

                    if sid > self.last_stream_id:
                        self.last_stream_id = sid

                    stream = _H2Stream(sid)
                    stream.closed_remote = end_stream
                    if end_stream:
                        await stream.receive_q.put({"type": "http.request", "body": b"", "more_body": False})
                    self.streams[sid] = stream
                    stream.task = asyncio.create_task(self._run_stream(stream, decoded_headers))

                elif ftype == FRAME_DATA:
                    stream = self.streams.get(sid)
                    pos = 0
                    pad_len = 0
                    if flags & FLAG_PADDED and payload:
                        pad_len = payload[0]
                        pos = 1
                    data_bytes = payload[pos:len(payload) - pad_len] if len(payload) >= pos + pad_len else b""
                    end_stream = bool(flags & FLAG_END_STREAM)

                    # Replenish flow-control windows for both connection and stream
                    if len(payload) > 0:
                        inc = struct.pack("!I", len(payload) & 0x7FFFFFFF)
                        await self._send_frame(FRAME_WINDOW_UPDATE, 0, 0, inc)
                        if sid > 0 and not end_stream:
                            await self._send_frame(FRAME_WINDOW_UPDATE, 0, sid, inc)

                    if stream is not None and not stream.closed_remote:
                        stream.closed_remote = end_stream
                        await stream.receive_q.put({
                            "type": "http.request",
                            "body": data_bytes,
                            "more_body": not end_stream,
                        })

                elif ftype == FRAME_RST_STREAM:
                    stream = self.streams.pop(sid, None)
                    if stream is not None:
                        await stream.receive_q.put({"type": "http.disconnect"})
                        if stream.task and not stream.task.done():
                            stream.task.cancel()

                elif ftype == FRAME_GOAWAY:
                    break

                elif ftype in (FRAME_PRIORITY, FRAME_WINDOW_UPDATE):
                    continue

        except (asyncio.IncompleteReadError, ConnectionError, OSError):
            pass
        finally:
            self.closed = True
            for s in list(self.streams.values()):
                if s.task and not s.task.done():
                    s.task.cancel()
            self.streams.clear()
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except Exception:
                pass


async def handle_http2_connection(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    app: Any,
    *,
    scheme: str = "https",
    initial_bytes: bytes = b"",
    server_version: str = "1.16.0",
    wsgi_adapter: Callable[..., Any] | None = None,
    is_wsgi_fn: Callable[[Any], bool] | None = None,
) -> None:
    """Entry point to serve an HTTP/2 connection on an active ``asyncio`` stream."""
    conn = HTTP2Connection(
        reader,
        writer,
        app,
        scheme=scheme,
        server_version=server_version,
        wsgi_adapter=wsgi_adapter,
        is_wsgi_fn=is_wsgi_fn,
    )
    await conn.run(initial_bytes=initial_bytes)
