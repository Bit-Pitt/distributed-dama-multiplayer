"""
Regole implementate: Dama Americana (English Draughts / Checkers)
- Presa obbligatoria (se esistono più catture, scelta libera).
- La promozione a Re termina immediatamente il turno.

+---------------------+--------------------------------+---------------------------------------+

| Caratteristica      | Pedina semplice (MAN)          | Re / Dama (KING)                      |
+---------------------+--------------------------------+---------------------------------------+

| Direzioni movimento | Solo 2 (diagonali avanti)      | Tutte e 4 (diagonali avanti/indietro) |
| Distanza passo      | 1 casella (2 se mangia)        | 1 casella (2 se mangia)               |
| Chi può mangiare?   | Sia MAN che KING               | Sia MAN che KING                      |
| Presa multipla      | Sì, ma solo in avanti          | Sì, in qualsiasi direzione            |
| Promozione          | Sull'ultima riga, ferma subito | Già promosso                          |
|                     | eventuali altre prese          |                                       |
+---------------------+--------------------------------+---------------------------------------+

"""

from __future__ import annotations

from .state import GameState
from .types import BOARD_SIZE, Color, Move, Piece, Square

# Movimenti diagonali: (dr, dc) = (delta_riga, delta_colonna)
_DIAGONALS = ((1, 1), (1, -1), (-1, 1), (-1, -1))


class IllegalMoveError(ValueError):
    pass


''' 
    Workflow delle regole: 
    -  legal_moves genera tutte le mosse legali 
    - apply_move ne applica una (rifiutando quelle illegali)
    - winner decide se la partita è finita. 

    Le altre funzioni sono helper privati.
'''


# controllo "Square" sia una casella valida (riga e colonna tra 0 e BOARD_SIZE-1)
def _inside(sq: Square) -> bool:
    return 0 <= sq[0] < BOARD_SIZE and 0 <= sq[1] < BOARD_SIZE

# Direzioni disponibili per una pedina (solo avanti se non è un re, tutte e 4 se è un re) 
# ["avanti" dipende dal colore della pedina "1" se white -1 se black]
def _directions(color: Color, king: bool):
    if king:
        return _DIAGONALS
    return tuple(d for d in _DIAGONALS if d[0] == color.forward)

# Mosse senza cattura di un SINGOLO pezzo: per ogni direzione ammessa, se la casella adiacente è dentro 
# la scacchiera e vuota (dest not in pieces), è una mossa. Restituisce Move((sq, dest)), un percorso di 2 caselle.
def _simple_moves(pieces: dict[Square, Piece], sq: Square, piece: Piece) -> list[Move]:
    moves = []
    for dr, dc in _directions(piece.color, piece.king):
        dest = (sq[0] + dr, sq[1] + dc)     #casella adiacente nella direzione (dr, dc)
        if _inside(dest) and dest not in pieces:
            moves.append(Move((sq, dest)))
    return moves

# Spiegata nel dettaglio alla fine del file, sotto il commento con le '''.
def _jumps(pieces: dict[Square, Piece], start: Square, piece: Piece) -> list[Move]:
    """Tutte le sequenze di salti massimali (anche di lunghezze diverse) a partire da 'start'."""
    """ Def di Massimale sotto ."""

    results: list[Move] = []
    # Genera tutte le mosse tramite DFS ricorsiva, per funzionare ogni stato della ricerce tiene: 
        # pos: dove si trova ora il pezzo durante la sequenza,
        # path: caselle toccate finora (parte da (start,)),
        # taken: pedine già catturate in questa sequenza,
        # king: se il pezzo è re in questo momento (può cambiare durante la sequenza).
        # Partenza: dfs(start, (start,), frozenset(), piece.king)  [può generare più di una seq (se stessa lunghezza)]
    def dfs(pos: Square, path: tuple[Square, ...], taken: frozenset[Square], king: bool) -> None:
        extended = False
        for dr, dc in _directions(piece.color, king):
            mid = (pos[0] + dr, pos[1] + dc)                #pezzo da saltare 
            land = (pos[0] + 2 * dr, pos[1] + 2 * dc)       # destinazione del salto
            if not _inside(land) or mid in taken:
                continue
            victim = pieces.get(mid)
            if victim is None or victim.color is piece.color:
                continue
            if land in pieces and land != start:  # la casella d'origine non deve contare come libera
                continue
            extended = True         #salto possibile, quindi la sequenza si estende
            new_path = path + (land,)
            if not king and land[0] == piece.color.promotion_row:           #termino la ricerca ricorsiva altrimenti continuo
                results.append(Move(new_path))  # la promozione termina la mossa
            else:
                dfs(land, new_path, taken | {mid}, king)        #proverà ad estendere il path  [aggiornando le info]

        # Se si arriva qui, significa che da pos non è possibile fare altri salti. (quindi questo percorso è Massimale) e va aggiunto a "results" altrimenti scartato
        # Se il percorso contiene almeno un salto (len(path) > 1), la sequenza è massimale e va salvata.
        if not extended and len(path) > 1:                      
            results.append(Move(path))

    dfs(start, (start,), frozenset(), piece.king)
    return results

# Le mosse legali sono tutte quelle in _jumps() se ne esitono altrimenti sono mosse normali
def legal_moves(state: GameState) -> list[Move]:
    """Mosse legali per il giocatore di turno. La presa è obbligatoria."""

    if state.resigned is not None:  # partita conclusa per resa
        return []
    mine = ...  # il resto invariato
    mine = [(sq, p) for sq, p in state.pieces.items() if p.color is state.turn]
    captures = [m for sq, p in mine for m in _jumps(state.pieces, sq, p)]
    if captures:
        return captures
    return [m for sq, p in mine for m in _simple_moves(state.pieces, sq, p)]

# L'applicazione della mossa vuol in realtà dire creare un nuovo "GameState"
def apply_move(state: GameState, move: Move) -> GameState:
    """Applica una mossa legale e restituisce il nuovo stato."""
    if move not in legal_moves(state):
        raise IllegalMoveError(f"mossa non legale: {move.path}")
    pieces = dict(state.pieces)   #prende il dizionario delle pedine e lo copia (perché GameState è immutabile)
    # muove il pezzo e cattura quelli in mezzo (se ce ne sono). Se il pezzo diventa re, lo promuove.
    piece = pieces.pop(move.origin)
    for sq in move.captured:
        del pieces[sq]
    if not piece.king and move.destination[0] == piece.color.promotion_row:
        piece = Piece(piece.color, king=True)
    pieces[move.destination] = piece
    return GameState(pieces, state.turn.opponent)       #nuovo game state immutabile

def resign(state: GameState, color: Color) -> GameState:
    """`color` si arrende (anche fuori dal proprio turno). Errore se la partita è già finita."""
    if winner(state) is not None:
        raise IllegalMoveError("partita già conclusa")
    return GameState(state.pieces, state.turn, resigned=color)

# Partita finita se un giocatore si è arreso o non ha mosse legali. 
# Restituisce il vincitore (o None se la partita non è finita).
def winner(state: GameState) -> Color | None:
    if state.resigned is not None:
        return state.resigned.opponent
    return None if legal_moves(state) else state.turn.opponent





''' 
La funzione _jumps() calcola tutte le sequenze di salti massimali a partire da una casella di partenza.

Attenzione a cosa vuol dire massimale: 
- se in una direzione hai 1 cattura e nell'altra 2 ==> entrambe le seq sono valide 
- Massimale nel senso che non puoi fermarti a metà del tipo che se fai una cattura e nella pos di arrivo è 
possibile fare un'altra cattura, allora la seq restituita deve fare quella cattura.

Nel dettaglio: 
_jumps(pieces, start, piece): 

Genera tutte le sequenze di salti possibili per il pezzo in start, con una DFS ricorsiva (dfs). 

Per ogni stato della ricerca tiene:
    pos: dove si trova ora il pezzo durante la sequenza,
    path: caselle toccate finora (parte da (start,)),
    taken: pedine già catturate in questa sequenza,
    king: se il pezzo è re in questo momento (può cambiare durante la sequenza).

Per ogni direzione calcola mid (la casella adiacente) e land (quella dopo, dove atterrerebbe). Un salto è valido se:
    land è dentro la scacchiera e mid non è in taken (non si salta due volte la stessa pedina),
    in mid c'è una pedina avversaria,
    land è libera, con un'eccezione: land != start perché la casella di partenza è stata lasciata dal pezzo, 
        quindi un re può tornarci passando in cerchio.

Notare che le pedine catturate restano in pieces fino alla fine (non le rimuoviamo durante la ricerca): 
per questo land in pieces le considera ancora occupate, e il pezzo non può atterrare dove c'era una pedina già mangiata.

Poi ci sono due casi:
    Promozione: se una pedina (non re) atterra sulla riga di promozione, la mossa termina lì (regola americana), 
                quindi aggiunge il percorso ai risultati senza ricorrere oltre.
    Altrimenti ricorre da land per vedere se si può proseguire.

La variabile extended serve a riconoscere la fine di un ramo: se da pos nessun salto è possibile (not extended) e il percorso contiene almeno un salto (len(path) > 1), la sequenza è massimale e va salvata. Conseguenza: le mosse restituite sono sempre sequenze complete. Non si può fermarsi a metà catena, e se esistono due continuazioni diverse tornano entrambe come mosse distinte (non vige la regola "prendi il massimo numero di pezzi", quella è della dama italiana).

Esempio: bianco in a1, nero in b2 e d4. Da a1 salta b2 e atterra in c3; da lì salta d4 e atterra in e5; da e5 non c'è altro. Risultato: un'unica mossa a1xc3xe5.

'''