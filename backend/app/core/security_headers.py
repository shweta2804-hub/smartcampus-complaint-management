"""Browser security headers (Phase 19).

The API only ever returns JSON (plus authenticated attachment downloads), so a
small, strict header set is enough and nothing here changes an API contract:

- ``X-Content-Type-Options: nosniff`` — stop browsers from re-interpreting a
  response as HTML/script based on its content.
- ``X-Frame-Options: DENY`` + ``frame-ancestors`` CSP — the API is never
  framed (clickjacking).
- ``Referrer-Policy: no-referrer`` — never leak the API URL to third parties.
- ``Permissions-Policy`` — the API needs no camera/microphone/geolocation.
- Production-only: ``Strict-Transport-Security`` (meaningful only over HTTPS)
  and a locked-down ``Content-Security-Policy``. CSP is *not* sent in
  development because it would break the Swagger UI at ``/docs``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, MutableMapping
from typing import Any

_Header = tuple[bytes, bytes]

_BASE_HEADERS: tuple[_Header, ...] = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"permissions-policy", b"geolocation=(), camera=(), microphone=()"),
)

_PRODUCTION_HEADERS: tuple[_Header, ...] = (
    (b"strict-transport-security", b"max-age=31536000; includeSubDomains"),
    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"),
)


class SecurityHeadersMiddleware:
    """Pure-ASGI middleware adding hardening headers to every HTTP response.

    Adds only headers the app has not set itself, so an endpoint that needs a
    different value (e.g. ``Content-Disposition`` on downloads) still wins.
    """

    def __init__(self, app: Callable[..., Awaitable[None]], *, production: bool) -> None:
        self.app = app
        self._headers: tuple[_Header, ...] = _BASE_HEADERS + (
            _PRODUCTION_HEADERS if production else ()
        )

    async def __call__(
        self,
        scope: MutableMapping[str, Any],
        receive: Callable[[], Awaitable[dict[str, Any]]],
        send: Callable[[MutableMapping[str, Any]], Awaitable[None]],
    ) -> None:
        if scope.get("type") != "http":
            # WebSocket/lifespan traffic carries no response headers.
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: MutableMapping[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                headers: list[_Header] = message.setdefault("headers", [])
                present = {name.lower() for name, _ in headers}
                for name, value in self._headers:
                    if name not in present:
                        headers.append((name, value))
            await send(message)

        await self.app(scope, receive, send_with_headers)


def header_names(*, production: bool) -> Iterable[str]:
    """Names of the headers this middleware adds (handy for tests/docs)."""
    return [name.decode("latin-1") for name, _ in _BASE_HEADERS + (
        _PRODUCTION_HEADERS if production else ()
    )]


__all__ = ["SecurityHeadersMiddleware", "header_names"]