from __future__ import annotations

# Codici settati per errori previsti dalla comunicazione  (stile HTTPs)

class Code:
    """Codici di errore attesi (non sono bug: fanno parte del protocollo)."""
    # partita
    NO_SUCH_GAME = "no_such_game"
    GAME_FULL = "game_full"
    BAD_TOKEN = "bad_token"
    BAD_SEQ = "bad_seq"
    CONFLICT = "conflict"
    NOT_YOUR_TURN = "not_your_turn"
    ILLEGAL_MOVE = "illegal_move"
    GAME_OVER = "game_over"
    # cluster
    NOT_LEADER = "not_leader"
    NODE_DOWN = "node_down"
    NO_WORKER = "no_worker"
    UNKNOWN_NODE = "unknown_node"
    NOT_PRIMARY = "not_primary"      # questo nodo non è (più) il primary della partita
    STALE_EPOCH = "stale_epoch"      # replica/promozione con epoch superato


class GameError(Exception):
    """Errore atteso. `data` porta informazioni extra (es. il leader da contattare)."""

    def __init__(self, code: str, message: str, **data):
        super().__init__(message)
        self.code = code
        self.data = data