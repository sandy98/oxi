# -*- coding: utf-8 -*-
"""TLS / HTTPS configuration helpers for OxiServer.

Provides hardened :class:`ssl.SSLContext` construction (TLS 1.2+ minimum,
configurable ALPN protocols for HTTP/1.1 and upcoming HTTP/2, and optional
mutual-TLS client certificate verification) plus a development helper to
generate local self-signed certificates via ``openssl``.
"""

from __future__ import annotations

import os
import ssl
import subprocess
from pathlib import Path
from typing import Sequence


def build_ssl_context(
    certfile: str | os.PathLike[str] | None = None,
    keyfile: str | os.PathLike[str] | None = None,
    *,
    password: str | None = None,
    ca_certs: str | os.PathLike[str] | None = None,
    alpn_protocols: Sequence[str] = ("h2", "http/1.1"),
    min_version: ssl.TLSVersion = ssl.TLSVersion.TLSv1_2,
    ciphers: str | None = None,
    verify_client: bool = False,
) -> ssl.SSLContext | None:
    """Build a hardened server :class:`ssl.SSLContext` from PEM cert/key files.

    Returns ``None`` when ``certfile`` is ``None`` or empty (plaintext HTTP).

    Args:
        certfile: Path to the PEM certificate (or fullchain) file.
        keyfile: Path to the PEM private key file (may be omitted if bundled
            inside ``certfile``).
        password: Optional passphrase for an encrypted private key.
        ca_certs: Optional CA bundle path for verifying client certificates
            (enables mutual TLS when combined with ``verify_client=True`` or
            when provided explicitly).
        alpn_protocols: Ordered ALPN protocol names advertised during the TLS
            handshake (defaults to ``("http/1.1",)``; ready for ``("h2", "http/1.1")``).
        min_version: Minimum allowed TLS protocol version (default TLS 1.2).
        ciphers: Optional OpenSSL cipher suite string.
        verify_client: Require a valid client certificate (``CERT_REQUIRED``)
            when ``ca_certs`` is supplied.

    Returns:
        ssl.SSLContext | None: Configured server SSL context, or ``None`` if
        TLS is not enabled.

    Raises:
        FileNotFoundError: If ``certfile``, ``keyfile``, or ``ca_certs`` does not exist.
        ssl.SSLError: If the certificate/key pair is invalid or mismatched.
    """
    if not certfile:
        return None

    cert_path = Path(certfile)
    if not cert_path.is_file():
        raise FileNotFoundError(f"TLS certificate file not found: {cert_path}")

    key_path: Path | None = None
    if keyfile:
        key_path = Path(keyfile)
        if not key_path.is_file():
            raise FileNotFoundError(f"TLS private key file not found: {key_path}")

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = min_version

    # Disable compression (CRIME defense) and prefer server cipher order
    if hasattr(ssl, "OP_NO_COMPRESSION"):
        ctx.options |= ssl.OP_NO_COMPRESSION
    if hasattr(ssl, "OP_CIPHER_SERVER_PREFERENCE"):
        ctx.options |= ssl.OP_CIPHER_SERVER_PREFERENCE

    if ciphers:
        ctx.set_ciphers(ciphers)

    ctx.load_cert_chain(
        certfile=str(cert_path),
        keyfile=str(key_path) if key_path is not None else None,
        password=password,
    )

    if ca_certs:
        ca_path = Path(ca_certs)
        if not ca_path.is_file():
            raise FileNotFoundError(f"TLS CA bundle file not found: {ca_path}")
        ctx.load_verify_locations(cafile=str(ca_path))
        ctx.verify_mode = ssl.CERT_REQUIRED if verify_client else ssl.CERT_OPTIONAL

    if alpn_protocols and getattr(ssl, "HAS_ALPN", False):
        ctx.set_alpn_protocols(list(alpn_protocols))

    return ctx


def resolve_tls_config(
    *,
    ssl_certfile: str | None = None,
    ssl_keyfile: str | None = None,
    ssl_keyfile_password: str | None = None,
    ssl_ca_certs: str | None = None,
    config: dict | None = None,
) -> tuple[str | None, str | None, str | None, str | None]:
    """Resolve effective TLS file paths from explicit args -> env vars -> config."""
    cfg = config or {}
    cert = ssl_certfile or os.environ.get("OXI_SSL_CERTFILE") or cfg.get("ssl_certfile") or None
    key = ssl_keyfile or os.environ.get("OXI_SSL_KEYFILE") or cfg.get("ssl_keyfile") or None
    pwd = (
        ssl_keyfile_password
        if ssl_keyfile_password is not None
        else (os.environ.get("OXI_SSL_KEYFILE_PASSWORD") or cfg.get("ssl_keyfile_password") or None)
    )
    ca = ssl_ca_certs or os.environ.get("OXI_SSL_CA_CERTS") or cfg.get("ssl_ca_certs") or None
    return cert, key, pwd, ca


def generate_self_signed_cert(
    certfile: str | os.PathLike[str],
    keyfile: str | os.PathLike[str],
    *,
    common_name: str = "localhost",
    days: int = 365,
    san_dns: Sequence[str] = ("localhost",),
    san_ips: Sequence[str] = ("127.0.0.1",),
) -> tuple[Path, Path]:
    """Generate a local development self-signed PEM cert + RSA key using ``openssl``.

    Args:
        certfile: Destination path for the PEM certificate.
        keyfile: Destination path for the PEM private key.
        common_name: X.509 Common Name (default ``"localhost"``).
        days: Validity period in days (default ``365``).
        san_dns: Subject Alternative Name DNS entries.
        san_ips: Subject Alternative Name IP entries.

    Returns:
        tuple[Path, Path]: ``(cert_path, key_path)``.
    """
    cert_path = Path(certfile)
    key_path = Path(keyfile)
    cert_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.parent.mkdir(parents=True, exist_ok=True)

    san_parts = [f"DNS:{d}" for d in san_dns] + [f"IP:{ip}" for ip in san_ips]
    cmd = [
        "openssl",
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-keyout",
        str(key_path),
        "-out",
        str(cert_path),
        "-days",
        str(int(days)),
        "-subj",
        f"/CN={common_name}",
    ]
    if san_parts:
        cmd.extend(["-addext", f"subjectAltName={','.join(san_parts)}"])

    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"openssl failed ({res.returncode}): {res.stderr.strip()}")
    return cert_path, key_path
