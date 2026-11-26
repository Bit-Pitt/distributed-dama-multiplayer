from __future__ import annotations

# Sul "filo" viaggiano solo dizionari con tipi semplici (str, int, bool, list, None).


def ok(**data) -> dict:
    return {"ok": True, **data}


def err(code: str, message: str) -> dict:
    return {"ok": False, "error": code, "message": message}