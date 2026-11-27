from __future__ import annotations

from .errors import GameError

# In "rete" viaggiano solo dizionari con tipi semplici (str, int, bool, list, None).  [Mai oggetti serializzati]


def ok(**data) -> dict:
    return {"ok": True, **data}


def err(code: str, message: str, **data) -> dict:
    return {"ok": False, "error": code, "message": message, **data}


def unwrap(reply: dict) -> dict:
    """Restituisce la risposta se ok, altrimenti alza GameError (con i dati extra)."""
    if reply["ok"]:
        return reply
    extra = {k: v for k, v in reply.items() if k not in ("ok", "error", "message")}
    raise GameError(reply["error"], reply["message"], **extra)