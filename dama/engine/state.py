from __future__ import annotations

from dataclasses import dataclass

from .types import BOARD_SIZE, Color, Piece, Square


@dataclass(frozen=True)
class GameState:
    """Stato della partita. Va trattato come immutabile: ogni mossa ne crea uno nuovo."""

    # Lo stato è definito univocamente da quali pedine ci sono su quali caselle e da chi deve muovere.
    pieces: dict[Square, Piece]
    turn: Color
    resigned: Color | None = None    # chi si è arreso (None = nessuno)

    # Inizializza mettendo tutte le pedine bianche e nere nelle loro posizioni iniziali (scure), 
    # dove a1=(0, 0) è scura   [tutte le caselle scure hanno riga+colonna pari]
    @classmethod
    def initial(cls) -> "GameState":
        pieces: dict[Square, Piece] = {}
        for row in range(BOARD_SIZE):
            for col in range(BOARD_SIZE):
                if (row + col) % 2 != 0:  # solo caselle scure (a1 è scura)
                    continue
                if row < 3:         #3 righe di pedine bianche (rank 1, 2, 3)
                    pieces[(row, col)] = Piece(Color.WHITE)
                elif row > 4:
                    pieces[(row, col)] = Piece(Color.BLACK)
        return cls(pieces, Color.WHITE)

    #rappresentazione testuale dello stato della partita, utile per il debug.
    def __str__(self) -> str:
        symbols = {
            (Color.WHITE, False): "o", (Color.WHITE, True): "O",
            (Color.BLACK, False): "x", (Color.BLACK, True): "X",
        }
        lines = []

        #reverse per stampare i rank in ordine decrescente (rank 8 in alto, rank 1 in basso)
        for row in reversed(range(BOARD_SIZE)):
            cells = []
            for col in range(BOARD_SIZE):
                p = self.pieces.get((row, col))     #ottieni pezzo (se non c'è, None)
                # se pezzo presente symbol corrispondente, altrimenti "." se casella scura, " " se casella chiara
                cells.append(symbols[(p.color, p.king)] if p else ("." if (row + col) % 2 == 0 else " "))
            lines.append(f"{row + 1} " + " ".join(cells))       # forma la riga
        lines.append("  " + " ".join("abcdefgh"))
        return "\n".join(lines)