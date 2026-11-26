from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

# (riga, colonna): riga 0 = lato del bianco (rank 1), colonna 0 = 'a'
Square = tuple[int, int]
BOARD_SIZE = 8

# Enum per permettere solo "w" e "b" come colori delle pedine.
# property per usare opponent, forward e promotion_row come attributi senza parentesi.
class Color(Enum):
    WHITE = "w"
    BLACK = "b"

    @property
    def opponent(self) -> "Color":
        return Color.BLACK if self is Color.WHITE else Color.WHITE

    @property
    def forward(self) -> int:
        """Direzione di avanzamento delle pedine (+1 = verso rank 8)."""
        return 1 if self is Color.WHITE else -1

    @property
    def promotion_row(self) -> int:
        return BOARD_SIZE - 1 if self is Color.WHITE else 0


@dataclass(frozen=True)
class Piece:
    color: Color
    king: bool = False


@dataclass(frozen=True)
class Move:
    """Una mossa è il percorso: origine + una o più caselle di arrivo.

    Un salto multiplo ha più di una casella di arrivo. Le pedine catturate
    si ricavano dal percorso, quindi due mosse sono uguali se e solo se hanno
    lo stesso percorso.
    """
    # mossa semplice: [(origine, arrivo)](es. da (2, 2) a (3, 3)):
    # salto multiplo cattura doppia: ((2, 2), (4, 4), (6, 6))
    path: tuple[Square, ...]
    # "..." significa che la tupla può contenere un numero qualsiasi di elementi (zero, uno o molti), tutti di tipo

    @property
    def origin(self) -> Square:
        return self.path[0]

    @property
    def destination(self) -> Square:
        return self.path[-1]    #ultima casella del percorso

    # Ricava automaticamente quali caselle avevano un nemico da rimuovere, guardando solo il percorso path
    # La cattura avviene solo se la distanza tra due caselle consecutive è 2 (salto), quindi si calcola la media delle coordinate per ottenere la casella del nemico.
    # Sotto la spiegazione più dettagliata
    @property
    def captured(self) -> tuple[Square, ...]:
        return tuple(
            ((a[0] + b[0]) // 2, (a[1] + b[1]) // 2)
            for a, b in zip(self.path, self.path[1:])
            if abs(a[0] - b[0]) == 2
        )

    # Restituisce True se è una cattura, False se è una mossa semplice.  (chiama il metodo)
    @property
    def is_capture(self) -> bool:
        return bool(self.captured)



# Captured: 
'''

1. zip(self.path, self.path[1:]): accoppia ogni tappa con quella subito successiva (i singoli "passi" del percorso).
	• Se path = ((2, 2), (4, 4), (6, 6)), lo zip produce due coppie (a, b):
		• Primo salto: a = (2, 2), b = (4, 4)
		• Secondo salto: a = (4, 4), b = (6, 6)
2. if abs(a[0] - b[0]) == 2: controlla se la differenza tra la riga di partenza a[0] e quella di arrivo b[0] è 2.
	• Se è 1, è stato un passo semplice (nessuno mangiato).
	• Se è 2, significa che il pezzo ha fatto un salto di 2 caselle scavalcando un nemico!
3. ((a[0] + b[0]) // 2, (a[1] + b[1]) // 2): calcola il punto medio tra a e b, cioè la casella esatta che sta in mezzo tra partenza e atterraggio (dove si trovava il nemico mangiato!).
	• Primo salto (2, 2) -> (4, 4): punto medio = ((2+4)//2, (2+4)//2) = (3, 3).
	• Secondo salto (4, 4) -> (6, 6): punto medio = ((4+6)//2, (4+6)//2) = (5, 5).
Risultato di move.captured: ((3, 3), (5, 5)).


'''