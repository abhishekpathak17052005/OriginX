"""Explicit operator-approved exact-URL retrieval, isolated from user input URLs.

Direct TLS to a validated public IP with the original hostname for SNI and
certificate validation. No redirects, proxies, cookies, credentials or scripts.
"""
from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
from datetime import datetime, timezone
from html.parser import HTMLParser
from time import monotonic
from urllib.parse import urljoin, urlsplit, unquote

MAX_BYTES = 512 * 1024
MAX_TEXT = 25_000
TIMEOUT = 5.0
_ID = re.compile(r"[A-Za-z0-9_-]{1,48}")
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}")


class AcquisitionError(RuntimeError):
    """Safe, user-facing acquisition failure."""


def approved_url(url: str) -> bool:
    try:
        if not isinstance(url, str) or len(url) > 1000 or not url.isascii() or any(ord(c) < 33 or ord(c) >= 127 for c in url) or "\\" in url:
            return False
        p = urlsplit(url)
        host = p.hostname or ""
        if p.scheme != "https" or p.netloc != host or not _HOST.fullmatch(host) or host.endswith((".localhost", ".local", ".internal", ".invalid")):
            return False
        if p.query or p.fragment or "?" in url or "#" in url or p.username or p.password or p.port:
            return False
        decoded = unquote(p.path, errors="strict")
        if decoded.startswith("//") or "\\" in decoded or any(ord(c) < 32 for c in decoded) or any(x in (".", "..") for x in decoded.split("/")):
            return False
        return True
    except (ValueError, UnicodeError):
        return False


def configured_sources() -> dict[str, str]:
    raw = os.getenv("EVIDENCE_APPROVED_URLS", "").strip()
    if not raw:
        return {}
    try:
        values = json.loads(raw)
        if not isinstance(values, dict) or len(values) > 12:
            raise ValueError
        if any(not _ID.fullmatch(key) or not approved_url(value) for key, value in values.items()) or len(values.values()) != len(set(values.values())):
            raise ValueError
        return values
    except (TypeError, ValueError):
        raise AcquisitionError("Approved evidence configuration is invalid.") from None


def _public_ip(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
        # Reject IPv4-mapped and transition mechanisms too; keep it conservative.
        if ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip not in ipaddress.ip_network("2000::/3")):
            return False
        return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or ip.is_unspecified)
    except ValueError:
        return False


def _resolve_public(host: str) -> str:
    addresses = sorted({item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})
    if not addresses or any(not _public_ip(ip) for ip in addresses):
        raise AcquisitionError("Approved source did not resolve exclusively to public addresses.")
    # Prefer IPv4 when available; do not perform a second DNS lookup on connect.
    return min(addresses, key=lambda ip: (":" in ip, ip))


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, ip: str):
        super().__init__(host, port=443, timeout=TIMEOUT, context=ssl.create_default_context())
        self._ip = ip

    def connect(self):
        # The numeric IP is pinned, the TLS hostname remains the original host.
        family = socket.AF_INET6 if ":" in self._ip else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            sock.settimeout(TIMEOUT)
            sock.connect((self._ip, 443))
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def _read_bytes(url: str) -> tuple[bytes, str]:
    if not approved_url(url):
        raise AcquisitionError("URL is not an approved HTTPS document.")
    p = urlsplit(url)
    conn = None
    deadline = monotonic() + 12
    try:
        ip = _resolve_public(p.hostname)
        if monotonic() >= deadline:
            raise AcquisitionError("Approved source timed out.")
        conn = _PinnedHTTPS(p.hostname, ip)
        conn.request("GET", p.path or "/", headers={"User-Agent": "OriginX-Evidence/1.0", "Accept": "text/plain, text/html", "Accept-Encoding": "identity", "Connection": "close"})
        response = conn.getresponse()
        if response.status != 200:
            raise AcquisitionError("Approved source did not return HTTP 200; redirects are not followed.")
        if response.getheader("Content-Encoding", "identity").lower() != "identity":
            raise AcquisitionError("Compressed source responses are not supported.")
        kind = response.headers.get_content_type()
        charset = (response.headers.get_content_charset() or "utf-8").lower()
        if kind not in {"text/plain", "text/html"} or charset not in {"utf-8", "utf8", "us-ascii", "ascii"}:
            raise AcquisitionError("Only UTF-8 plain text or HTML documents are supported.")
        lengths = response.headers.get_all("Content-Length", [])
        transfers = response.headers.get_all("Transfer-Encoding", [])
        if len(lengths) > 1 or (transfers and (lengths or transfers != ["chunked"])):
            raise AcquisitionError("Ambiguous or unsupported response framing.")
        length = lengths[0] if lengths else None
        if length is not None and (not length.isascii() or not length.isdigit() or len(length) > 10 or int(length) > MAX_BYTES):
            raise AcquisitionError("Approved document exceeds the response size limit.")
        chunks = []
        size = 0
        while True:
            if monotonic() >= deadline:
                raise AcquisitionError("Approved source timed out.")
            part = response.read1(min(8192, MAX_BYTES + 1 - size))
            if not part:
                break
            size += len(part)
            if size > MAX_BYTES:
                raise AcquisitionError("Approved document exceeds the response size limit.")
            chunks.append(part)
        if length is not None and size != int(length):
            raise AcquisitionError("Approved response was incomplete.")
        return b"".join(chunks), kind
    except AcquisitionError:
        raise
    except (OSError, http.client.HTTPException, ValueError):
        raise AcquisitionError("Approved document could not be retrieved.") from None
    finally:
        if conn is not None:
            conn.close()


class _ArticleParser(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
    SKIP = {"script", "style", "nav", "footer", "aside", "form", "noscript", "template", "svg", "header"}
    BLOCKS = {"p", "h1", "h2", "h3", "li", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.article, self.main = [], []
        self.title_parts = []
        self.links = {"article": [], "main": []}
        self.meta = {}
        self.canonical = None

    def _targets(self):
        if self.SKIP.intersection(self.stack):
            return []
        return [name for name in ("article", "main") if name in self.stack]

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            key = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or "").lower()
            if key in {"article:published_time", "datepublished", "article:modified_time", "datemodified", "og:site_name", "author"}:
                self.meta.setdefault(key, (attrs.get("content") or "")[:500])
        if tag == "link" and "canonical" in (attrs.get("rel") or "").lower().split():
            self.canonical = self.canonical or (attrs.get("href") or "")[:2000]
        if tag not in self.VOID:
            if len(self.stack) >= 128:
                raise ValueError("HTML nesting limit")
            self.stack.append(tag)
        if tag in self.BLOCKS or tag == "br":
            for name in self._targets():
                getattr(self, name).append("\n")
        if tag == "a" and attrs.get("href"):
            for name in self._targets():
                if len(self.links[name]) < 50:
                    self.links[name].append(attrs["href"][:2000])

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in self.BLOCKS:
            for name in self._targets():
                getattr(self, name).append("\n")
        if tag in self.stack:
            # Tolerate malformed HTML, never execute or interpret embedded scripts.
            last = len(self.stack) - 1 - self.stack[::-1].index(tag)
            del self.stack[last:]

    def handle_data(self, data):
        if "title" in self.stack and len(self.title_parts) < 100:
            self.title_parts.append(data)
        if self.BLOCKS.intersection(self.stack):
            for name in self._targets():
                getattr(self, name).append(data.replace("\n", " "))


def extract_document(raw: bytes, mime: str, url: str) -> dict:
    from app.services.evidence_graph import citation_url
    try:
        decoded = raw.decode("utf-8-sig", errors="strict")
    except UnicodeError:
        raise AcquisitionError("Approved document is not valid UTF-8.") from None
    metadata = {}
    link_urls = []
    canonical = None
    if mime == "text/plain":
        body, title, extraction = decoded, "", "plain_text"
    elif mime == "text/html":
        parser = _ArticleParser()
        try:
            parser.feed(decoded)
            parser.close()
        except (ValueError, AssertionError):
            raise AcquisitionError("HTML could not be extracted safely.") from None
        clean = lambda parts: "\n".join(line for line in (" ".join(x.split()) for x in "".join(parts).splitlines()) if line)
        body = clean(parser.article)
        scope = "article" if body else "main"
        body = body or clean(parser.main)
        title = " ".join("".join(parser.title_parts).split())[:300]
        metadata = parser.meta
        def safe_link(href):
            try:
                return citation_url(urljoin(url, href)) if href else None
            except ValueError:
                return None
        canonical = safe_link(parser.canonical)
        for href in parser.links[scope]:
            linked = safe_link(href)
            if linked and linked not in link_urls:
                link_urls.append(linked)
        extraction = f"html_{scope}_blocks"
    else:
        raise AcquisitionError("Approved document format is not supported.")
    if not body.strip() or len(body) > MAX_TEXT:
        raise AcquisitionError("No bounded article/main text was extracted (maximum 25,000 characters).")
    return {"url": url, "title": title or urlsplit(url).hostname, "body": body,
            "publisher": metadata.get("og:site_name") or "", "author": metadata.get("author") or None,
            "published_at": metadata.get("article:published_time") or metadata.get("datepublished"),
            "modified_at": metadata.get("article:modified_time") or metadata.get("datemodified"),
            "declared_canonical": canonical, "links": link_urls,
            "role": "unknown", "acquisition": "approved_fetch", "extraction": extraction,
            "raw_sha256": hashlib.sha256(raw).hexdigest(), "raw_bytes": len(raw),
            "retrieved_at": datetime.now(timezone.utc).isoformat()}


def retrieve_document(url: str) -> dict:
    # Called only after resolving a source ID against the operator configuration.
    raw, mime = _read_bytes(url)
    return extract_document(raw, mime, url)
