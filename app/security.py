"""Proteção das rotas locais contra outros sites abertos no navegador.

Escutar só em 127.0.0.1 não basta: qualquer página pode disparar um POST para
http://127.0.0.1:<porta> (CSRF) ou apontar um domínio próprio para 127.0.0.1
(DNS rebinding). Este middleware ASGI vale para HTTP e WebSocket:

- `Host` precisa ser local (ou estar em `server.allowed_hosts`);
- `Origin`, quando enviado, precisa ser a própria origem do painel;
- `Sec-Fetch-Site`, em métodos que alteram estado, não pode indicar outro site.

Clientes sem navegador (curl, scripts) não enviam esses cabeçalhos e seguem funcionando.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Iterable
from urllib.parse import urlsplit

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
WS_POLICY_VIOLATION = 1008


def _hostname(netloc: str) -> str | None:
    try:
        return urlsplit(f"//{netloc}").hostname
    except ValueError:
        return None


def rejection_reason(method: str, headers: dict[str, str],
                     allowed_hosts: Iterable[str] = ()) -> str | None:
    """Motivo para recusar o pedido, ou None se ele é aceitável. Chaves em minúsculas."""
    host = headers.get("host", "")
    allowed = LOCAL_HOSTS | {h.lower() for h in allowed_hosts}
    if _hostname(host) not in allowed:
        return "Host não permitido"
    origin = headers.get("origin")
    if origin is not None and origin.lower() not in (f"http://{host}".lower(), f"https://{host}".lower()):
        return "pedido vindo de outra origem"
    if method not in SAFE_METHODS and headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return "pedido vindo de outro site"
    return None


class LocalOnlyMiddleware:
    """Middleware ASGI; `get_allowed_hosts` é lido a cada pedido (config carregado depois)."""

    def __init__(self, app: Any, get_allowed_hosts: Callable[[], Iterable[str]] = tuple) -> None:
        self.app = app
        self.get_allowed_hosts = get_allowed_hosts

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        reason = rejection_reason(scope.get("method", "GET"), headers, self.get_allowed_hosts())
        if scope["type"] == "websocket":
            if reason:
                await send({"type": "websocket.close", "code": WS_POLICY_VIOLATION, "reason": ""})
                return
            await self.app(scope, receive, send)
            return
        if reason:
            body = json.dumps({"ok": False, "result": "forbidden", "detail": reason},
                              ensure_ascii=False).encode("utf-8")
            await send({"type": "http.response.start", "status": 403, "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return

        async def send_no_framing(message: dict[str, Any]) -> None:
            # impede que outro site embuta o painel num iframe e induza cliques
            if message["type"] == "http.response.start":
                message = {**message, "headers": [
                    *message.get("headers", []),
                    (b"content-security-policy", b"frame-ancestors 'none'"),
                    (b"x-frame-options", b"DENY")]}
            await send(message)

        await self.app(scope, receive, send_no_framing)
