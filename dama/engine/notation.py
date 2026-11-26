from __future__ import annotations

import re

from .state import GameState
from .rules import IllegalMoveError, apply_move, legal_moves, resign
from .types import Color, Move, Square

_FILES = "abcdefgh"
RESIGN_PREFIX = "resign:"

# Traduce tra rappresentazione testuale e oggetti interni (Square, Move) per input/output dell'utente.


# Esempio: b5 --> (4, 1)   (riga 4, colonna 1)   (rank 5, file b)
def square_to_str(sq: Square) -> str:
    return f"{_FILES[sq[1]]}{sq[0] + 1}"

# Esempio: (4, 1) --> b5
def str_to_square(text: str) -> Square:
    if not re.fullmatch(r"[a-h][1-8]", text):
        raise ValueError(f"casella non valida: {text!r}")
    return (int(text[1]) - 1, _FILES.index(text[0]))

# Esempio: Move(((2, 2), (4, 4), (6, 6))) --> c3xe5xg7
def move_to_str(move: Move) -> str:
    sep = "x" if move.is_capture else "-"
    return sep.join(square_to_str(sq) for sq in move.path)

# Esempio: c3xe5xg7 --> Move(((2, 2), (4, 4), (6, 6)))
def move_from_str(state: GameState, text: str) -> Move:
    """Interpreta 'c3-d4' / 'c3xe5xg7' cercando la mossa tra quelle legali."""
    try:
        path = tuple(str_to_square(s) for s in re.split(r"[-x]", text.strip().lower()))
    except ValueError as exc:
        raise IllegalMoveError(str(exc)) from exc
    candidate = Move(path)
    if candidate not in legal_moves(state):
        raise IllegalMoveError(f"mossa non legale: {text}")
    return candidate


def resign_to_str(color: Color) -> str:
    return f"{RESIGN_PREFIX}{color.value}"


# Dato il log delle mosse ricostruisce lo stato della partita
def replay(log: list[str]) -> GameState:
    """Ricostruisce lo stato a partire dal log di mosse (fonte di verità)."""
    state = GameState.initial()
    for text in log:
        if text.startswith(RESIGN_PREFIX):
            try:
                color = Color(text[len(RESIGN_PREFIX):])
            except ValueError as exc:
                raise IllegalMoveError(f"resa non valida: {text!r}") from exc
            state = resign(state, color)
        else:
            state = apply_move(state, move_from_str(state, text))
    return state