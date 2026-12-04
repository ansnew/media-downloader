"""URL validation for outbound downloads.

Shared module: only ctypes-free standard library plus requests-compatible
URL strings. Blocks localhost, loopback, private, link-local, reserved,
and multicast targets so downloads can never reach internal services,
and can pin hosts to an allowlist for update channels.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse


class URLBlockedError(RuntimeError):
    """Raised when a URL is refused by the guard."""


# Hosts the app trusts for its own update channels (app releases, FFmpeg builds).
RELEASE_HOSTS = frozenset({
    "github.com",
    "api.github.com",
    "objects.githubusercontent.com",
    "raw.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "www.gyan.dev",
})

_BLOCKED_HOSTNAMES = {"localhost"}


def _is_blocked_address(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def validate_http_url(url: str, allowed_hosts=None) -> str:
    """Validate an outbound http/https URL; returns the URL or raises.

    - scheme must be http or https
    - hostname must exist and not be localhost/.local
    - every resolved address must be public (blocks loopback, private,
      link-local incl. cloud metadata, reserved, multicast)
    - when allowed_hosts is given, the hostname must be in that set
    """
    parsed = urlparse(str(url).strip())
    if parsed.scheme not in ("http", "https"):
        raise URLBlockedError(f"Only http/https URLs are allowed: {url!r}")

    host = parsed.hostname
    if not host:
        raise URLBlockedError(f"URL has no host: {url!r}")
    host = host.strip("[]").lower()
    if host in _BLOCKED_HOSTNAMES or host.endswith(".local") or host.endswith(".localhost"):
        raise URLBlockedError(f"Blocked host: {host!r}")

    if allowed_hosts is not None and host not in {h.lower() for h in allowed_hosts}:
        raise URLBlockedError(f"Host {host!r} is not in the allowed update hosts")

    # Literal IPs are checked directly; names are resolved so a hostname
    # that silently points at an internal address is caught too.
    literal_ip = None
    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = None
    if literal_ip is not None and _is_blocked_address(literal_ip):
        raise URLBlockedError(f"Blocked address: {host!r}")
    if literal_ip is None:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        try:
            infos = socket.getaddrinfo(host, port)
        except socket.gaierror as exc:
            raise URLBlockedError(f"Could not resolve host {host!r}: {exc}") from exc
        for _family, _type, _proto, _canonname, sockaddr in infos:
            try:
                ip = ipaddress.ip_address(sockaddr[0])
            except ValueError:
                continue
            if _is_blocked_address(ip):
                raise URLBlockedError(f"Host {host!r} resolves to a blocked address ({sockaddr[0]})")

    return str(url).strip()
