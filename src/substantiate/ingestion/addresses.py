"""Refuse fetches that would reach a private, loopback or link-local address.

This is the server-side request forgery guard. Every hop goes through
`public_only` (the fetcher's required `check_url`). The check resolves the host
and inspects every returned address, so a hostname that points at a private
address is refused too.

Residual risk: the fetcher connects by hostname, so a DNS answer can change
between this check and the connection (DNS rebinding). Closing that needs
connecting to the checked address itself. Recorded in the threat model (phase 11).
"""

import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import urlsplit

from substantiate.ingestion import denylist as denylist_module
from substantiate.ingestion.fetcher import FetchError

ALLOWED_SCHEMES = frozenset({"http", "https"})

Resolver = Callable[[str, int], list[str]]


class UnsafeAddress(FetchError):
    pass


def _system_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global


def public_only(
    url: str,
    *,
    resolve: Resolver = _system_resolver,
    denylist: frozenset[str] | None = None,
) -> None:
    """Raise UnsafeAddress unless the URL uses http(s) and every address is public.

    A host on the denylist is refused before it is resolved. `denylist` defaults to
    the list in fetch_denylist.txt. `resolve` is replaceable, so tests need no DNS.
    """
    parts = urlsplit(url)
    if parts.scheme not in ALLOWED_SCHEMES:
        raise UnsafeAddress(f"scheme {parts.scheme!r} is not allowed: {url}")
    host = parts.hostname
    if not host:
        raise UnsafeAddress(f"URL has no host: {url}")
    hosts = denylist_module.default() if denylist is None else denylist
    if denylist_module.is_denied(url, hosts):
        raise denylist_module.DeniedHost(f"{host} is on the fetch denylist")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as error:  # e.g. ":99999" or ":abc"
        raise UnsafeAddress(f"invalid port in {url}") from error
    try:
        addresses = resolve(host, port)
    except OSError as error:
        raise UnsafeAddress(f"cannot resolve {host}: {error}") from error
    if not addresses:
        raise UnsafeAddress(f"{host} resolves to no address")
    for address in addresses:
        if not _is_public(address):
            raise UnsafeAddress(f"{host} resolves to non-public address {address}")
