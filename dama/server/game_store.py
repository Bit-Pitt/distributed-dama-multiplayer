from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass, field

from ..common.errors import Code, GameError
from ..engine import (
    Color, GameState, IllegalMoveError, apply_move, move_from_str, move_to_str,
    resign as engine_resign, resign_to_str, winner,
)

# Ogni partita effettiva sarà tenuta dal server con questa classe :
# - GameState è l'oggetto dell'engine
# - token etc    (@dataclass evita di riscriver il solito codice boilerplate)
@dataclass
class Game:
    game_id: str
    log: list[str] = field(default_factory=list)  # fonte di verità; seq = len(log)  {SEQ: criterio per decidere se accettare o meno richieste}
    state: GameState = field(default_factory=GameState.initial)  # cache derivata dal log
    tokens: dict[str, Color] = field(default_factory=dict)  # token -> colore
    winner: Color | None = None
    epoch: int = 0  #  {epoch: incrementato ogni volta che crash un server [per detectare server autoritario]}
    lock: threading.Lock = field(default_factory=threading.Lock)           # ogni game ha il suo lock


def _ply_color(seq: int) -> Color:
    """Chi muove alla posizione `seq` del log (i turni alternano, il bianco inizia)."""
    return Color.WHITE if seq % 2 == 0 else Color.BLACK

# Contiene tutti i singoli game, indicizzati da una stringa
class GameStore:
    """Tutte le partite in memoria. Nessuna dipendenza da Pyro: testabile da sola."""

    def __init__(self) -> None:
        self._games: dict[str, Game] = {}
        self._lock = threading.Lock()               #lock su game store (contiene tutte le partite)

    # Ricerca tramite stringa di un game
    # ---------- helper ----------
    def _get(self, game_id: str) -> Game:
        with self._lock:
            game = self._games.get(game_id)
        if game is None:
            raise GameError(Code.NO_SUCH_GAME, f"partita inesistente: {game_id}")
        return game

    # Permette di verificare il token se presente nel game (ovvero se il giocatore è autentico)
    @staticmethod
    def _color_of(game: Game, token: str) -> Color:
        color = game.tokens.get(token)
        if color is None:
            raise GameError(Code.BAD_TOKEN, "token non valido")
        return color

    # stato della partita 
    @staticmethod
    def _status(game: Game) -> dict:
        return {
            "epoch": game.epoch,
            "seq": len(game.log),
            "over": game.winner is not None,
            "winner": game.winner.value if game.winner else None,
        }
    ###########################
    # ---------- API ----------
    ###########################
    # Api fornite al client    [Derivano diretto dalle funzionalità SRS]


    
    # API per creare una partita:   (l'id è quello che il client avrebbe dovuto ricevere dal leader)
    def create_game(self, game_id: str | None = None) -> str:
        """Crea una partita. Con `game_id` (assegnato dal leader) è idempotente."""
        with self._lock:
            if game_id is not None:
                self._games.setdefault(game_id, Game(game_id))
                return game_id
            game_id = secrets.token_hex(3)        #libreria per generare il gameID
            while game_id in self._games:         #mi assicuro sia diverso tra gli esistenti
                game_id = secrets.token_hex(3)
            self._games[game_id] = Game(game_id)
        return game_id

    # Client prova a entrare in una partita di un certo id  (c'è posto se non sono già presenti due token)
    def join_game(self, game_id: str) -> dict:
        game = self._get(game_id)
        with game.lock:
            taken = set(game.tokens.values())
            for color in (Color.WHITE, Color.BLACK):
                if color not in taken:
                    token = secrets.token_urlsafe(16)       #genero token
                    game.tokens[token] = color
                    return {"token": token, "color": color.value}           #mando al client
        raise GameError(Code.GAME_FULL, "partita al completo")

    # Client prova ad effettuare una mossa
    # Controllo su:  game_id, seq (detect duplicati etc), mossa etc 
    # Se passa tutto esegue la mossa
    def make_move(self, game_id: str, token: str, move_text: str, seq: int) -> dict:
        game = self._get(game_id)               #se non esiste restituito errore client
        with game.lock:
            color = self._color_of(game, token)
            text = move_text.strip().lower()
            n = len(game.log)
            if seq < 0 or seq > n:
                raise GameError(Code.BAD_SEQ, f"seq {seq} fuori range (log lungo {n})")
            if seq < n:  # possibile retry di una mossa già applicata
                if game.log[seq] == text and _ply_color(seq) is color:
                    return self._status(game)
                raise GameError(Code.CONFLICT, f"alla posizione {seq} c'è già '{game.log[seq]}'")
            if game.winner is not None:
                raise GameError(Code.GAME_OVER, "partita già conclusa")
            if color is not game.state.turn:
                raise GameError(Code.NOT_YOUR_TURN, "non è il tuo turno")
            try:
                move = move_from_str(game.state, text)          # controlla  mossa se applicabile
            except IllegalMoveError as exc:
                raise GameError(Code.ILLEGAL_MOVE, str(exc)) from exc
            game.state = apply_move(game.state, move)       #applica mossa  
            # aggiorna stato partita
            game.log.append(move_to_str(move))
            game.winner = winner(game.state)
            return self._status(game)

    # Permette al Client di arrendersi  (con controllo tramite token)
    def resign(self, game_id: str, token: str) -> dict:
        """Idempotente per natura: non serve controllo su seq (la partita è già finita)"""
        game = self._get(game_id)
        with game.lock:
            color = self._color_of(game, token)
            if game.state.resigned is color:  # retry
                return self._status(game)
            if game.winner is not None:
                raise GameError(Code.GAME_OVER, "partita già conclusa")
            game.state = engine_resign(game.state, color)
            game.log.append(resign_to_str(color))
            game.winner = winner(game.state)
            return self._status(game)
        
    #Permette di ottenere la lista di mosse da "seq" in poi 
    #  (uno spettatore ad esempio può "entrare a guardare a metà partita con seq=0")
    def get_moves_since(self, game_id: str, seq: int) -> dict:
        game = self._get(game_id)
        with game.lock:
            n = len(game.log)
            if seq < 0 or seq > n:
                raise GameError(Code.BAD_SEQ, f"seq {seq} fuori range (log lungo {n})")
            return {**self._status(game), "moves": game.log[seq:]}

    # Permette al client di ottenere la lista dei game attivi 
    def list_games(self) -> list[dict]:
        with self._lock:
            games = list(self._games.values())
        return [
            {"game_id": g.game_id, "players": len(g.tokens),
             "moves": len(g.log), "over": g.winner is not None}
            for g in games
        ]