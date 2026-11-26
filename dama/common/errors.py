from __future__ import annotations

# Codici settati per errori previsti dalla comunicazione  (stile HTTPs)
class Code:
    """Codici di errore attesi (non sono bug: fanno parte del protocollo)."""
    NO_SUCH_GAME = "no_such_game"
    GAME_FULL = "game_full"
    BAD_TOKEN = "bad_token"
    BAD_SEQ = "bad_seq"
    CONFLICT = "conflict"
    NOT_YOUR_TURN = "not_your_turn"
    ILLEGAL_MOVE = "illegal_move"
    GAME_OVER = "game_over"


class GameError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code