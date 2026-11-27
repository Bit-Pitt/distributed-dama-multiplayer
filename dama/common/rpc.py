from __future__ import annotations

import Pyro5.api
import Pyro5.errors


class Unreachable(Exception):
    """Il nodo non risponde (crash, rete, timeout, oggetto non registrato)."""


def call(uri: str, method: str, *args, timeout: float):
    """Chiamata remota con timeout. Un proxy per chiamata (i proxy non sono thread-safe)."""
    try:
        with Pyro5.api.Proxy(uri) as proxy:
            proxy._pyroTimeout = timeout
            return getattr(proxy, method)(*args)
    except Pyro5.errors.PyroError as exc:
        raise Unreachable(str(exc)) from exc