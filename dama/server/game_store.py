
from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass, field
from typing import Callable

from ..common.errors import Code, GameError
from ..engine import (
    Color, GameState, IllegalMoveError, apply_move, move_from_str, move_to_str,
    replay, resign as engine_resign, resign_to_str, winner,
)

PRIMARY, BACKUP, FENCED = "primary", "backup", "fenced"

# Ogni partita effettiva sarà tenuta dal server con questa classe :
# - GameState è l'oggetto dell'engine
# - token etc    (@dataclass evita di riscriver il solito codice boilerplate)
@dataclass
class Game:
    game_id: str
    log: list[str] = field(default_factory=list)  # fonte di verità; seq = len(log) {SEQ: criterio per decidere se accettare o meno richieste}
    state: GameState = field(default_factory=GameState.initial)  # cache (solo sul primary)
    tokens: dict[str, Color] = field(default_factory=dict)  # token -> colore
    winner: Color | None = None
    epoch: int = 0                 # +1 a ogni promozione del backup  {epoch: incrementato ogni volta che crash un server [per detectare server autoritario]}
    role: str = PRIMARY            # primary | backup | fenced (ex primary scavalcato)
    peer_id: int | None = None     # primary: il suo backup; backup: il suo primary
    lock: threading.Lock = field(default_factory=threading.Lock)


def _ply_color(seq: int) -> Color:
    """Chi muove alla posizione `seq` del log (i turni alternano, il bianco inizia)."""
    return Color.WHITE if seq % 2 == 0 else Color.BLACK

# Contiene tutti i singoli game, indicizzati da una stringa per un certo nodo
class GameStore:
    """Tutte le partite di un nodo in memoria (come primary o come backup).

    Nessuna dipendenza da Pyro. La replica passa da `replicate(peer_id, snapshot)`,
    che il Node collega alla rete; senza di essa il store funziona da solo.
    """

    def __init__(self, node_id: int | None = None) -> None:
        self.node_id = node_id
        self.replicate: Callable[[int, dict], str] | None = None  # -> "ok" | "down" | "stale"
        self._games: dict[str, Game] = {}
        self._lock = threading.Lock()        #lock per il solito motivo di risorsa condivisa tra più thread

    # # Ricerca tramite stringa di un game
    # ---------- helper ----------
    def _get(self, game_id: str) -> Game:
        with self._lock:
            game = self._games.get(game_id)
        if game is None:
            raise GameError(Code.NO_SUCH_GAME, f"partita inesistente: {game_id}")
        return game

    # Controllo se il nodo è il primario della partita
    @staticmethod
    def _check_primary(game: Game) -> None:
        if game.role != PRIMARY:
            raise GameError(Code.NOT_PRIMARY, "questo nodo non è il primary della partita")
        
    # Permette di verificare il token se presente nel game (ovvero se il giocatore è autentico)
    @staticmethod
    def _color_of(game: Game, token: str) -> Color:
        color = game.tokens.get(token)
        if color is None:
            raise GameError(Code.BAD_TOKEN, "token non valido")
        return color

    @staticmethod
    def _status(game: Game) -> dict:
        return {
            "epoch": game.epoch,
            "seq": len(game.log),
            "over": game.winner is not None,
            "winner": game.winner.value if game.winner else None,
        }

    # Stato di partite del primary (io sono il suo secondario)
    def _snapshot(self, game: Game) -> dict:
        return {
            "game_id": game.game_id,
            "epoch": game.epoch,
            "log": list(game.log),
            "tokens": {t: c.value for t, c in game.tokens.items()},
            "primary_id": self.node_id,
        }

    # Sincronizzazione con lo stato del primario
    def _sync_backup(self, game: Game) -> None:
        """Replica SINCRONA dello stato sul backup (con il lock della partita preso).

        Backup irraggiungibile -> si continua senza (peer_id = None).
        Backup con epoch superiore -> sono stato scavalcato: fencing, non confermo nulla.
        """
        if game.peer_id is None or self.replicate is None:
            return
        result = self.replicate(game.peer_id, self._snapshot(game))
        if result == "down":
            game.peer_id = None
        elif result == "stale":
            game.role = FENCED
            raise GameError(Code.NOT_PRIMARY, "questo nodo non è più il primary della partita")


    ###########################
    # ---------- API ----------
    ###########################
    # Api fornite al client    [Derivano diretto dalle funzionalità SRS]

    # ---------- API sul primary ----------

    # API per creare una partita:   (l'id è quello che il client avrebbe dovuto ricevere dal leader)
    def create_game(self, game_id: str | None = None, backup_id: int | None = None) -> str:
        """Crea una partita come primary. Con `game_id` (deciso dal leader) è idempotente."""
        with self._lock:
            if game_id is not None and game_id in self._games:
                return game_id
            while game_id is None or game_id in self._games:
                game_id = secrets.token_hex(3)
            game = Game(game_id, peer_id=backup_id)
            self._games[game_id] = game
        with game.lock:
            self._sync_backup(game)  # copia iniziale sul backup
        return game_id

   
    def peer_of(self, game_id: str) -> int | None:
        return self._get(game_id).peer_id

    # Client prova a entrare in una partita di un certo id  (c'è posto se non sono già presenti due token)
    def join_game(self, game_id: str) -> dict:
        game = self._get(game_id)
        with game.lock:
            self._check_primary(game)
            taken = set(game.tokens.values())
            for color in (Color.WHITE, Color.BLACK):
                if color not in taken:
                    token = secrets.token_urlsafe(16)
                    game.tokens[token] = color
                    self._sync_backup(game)  # anche i token: dopo un failover i giocatori restano validi
                    return {"token": token, "color": color.value}
        raise GameError(Code.GAME_FULL, "partita al completo")

    # Client prova ad effettuare una mossa  (controllo diretto su seq etc, non la logica di gioco)
    def make_move(self, game_id: str, token: str, move_text: str, seq: int) -> dict:
        game = self._get(game_id)
        with game.lock:
            self._check_primary(game)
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
                move = move_from_str(game.state, text)
            except IllegalMoveError as exc:
                raise GameError(Code.ILLEGAL_MOVE, str(exc)) from exc
            game.state = apply_move(game.state, move)
            game.log.append(move_to_str(move))
            game.winner = winner(game.state)
            self._sync_backup(game)  # la mossa è confermata solo dopo la replica
            return self._status(game)

    # Per arrendersi (con controllo tramite token)
    def resign(self, game_id: str, token: str) -> dict:
        """Idempotente per natura: non serve seq."""
        game = self._get(game_id)
        with game.lock:
            self._check_primary(game)
            color = self._color_of(game, token)
            if game.state.resigned is color:  # retry
                return self._status(game)
            if game.winner is not None:
                raise GameError(Code.GAME_OVER, "partita già conclusa")
            game.state = engine_resign(game.state, color)
            game.log.append(resign_to_str(color))
            game.winner = winner(game.state)
            self._sync_backup(game)
            return self._status(game)
        
    #Permette di ottenere la lista di mosse da "seq" in poi 
    #  (uno spettatore ad esempio può "entrare a guardare a metà partita con seq=0")
    def get_moves_since(self, game_id: str, seq: int) -> dict:
        game = self._get(game_id)
        with game.lock:  # stesso lock della replica: nessuno legge mosse non ancora replicate
            self._check_primary(game)
            n = len(game.log)
            if seq < 0 or seq > n:
                raise GameError(Code.BAD_SEQ, f"seq {seq} fuori range (log lungo {n})")
            return {**self._status(game), "moves": game.log[seq:]}

    # ---------- API sul backup ----------
    def install_snapshot(self, snap: dict) -> None:
        """Il primary mi manda lo stato completo (log + token). Rifiuto epoch superati."""
        game_id, epoch = snap["game_id"], snap["epoch"]
        with self._lock:
            game = self._games.setdefault(game_id, Game(game_id, role=BACKUP, epoch=epoch))
        with game.lock:
            if game.role != BACKUP or epoch < game.epoch:
                raise GameError(Code.STALE_EPOCH, "snapshot con epoch superato")
            game.log = list(snap["log"])
            game.tokens = {t: Color(c) for t, c in snap["tokens"].items()}
            game.epoch = epoch
            game.peer_id = snap["primary_id"]

    # Mi promuovo primario come ordine dal leader
    def promote(self, game_id: str, epoch: int) -> None:
        """Ordine del leader: il backup diventa primary con un epoch più alto."""
        game = self._get(game_id)
        with game.lock:
            if game.role == PRIMARY and game.epoch >= epoch:
                return  # già promossa (retry)
            if game.role != BACKUP or epoch <= game.epoch:
                raise GameError(Code.STALE_EPOCH, "promozione non valida")
            game.state = replay(game.log)  # lo stato si ricostruisce dal log
            game.winner = winner(game.state)
            game.role, game.epoch, game.peer_id = PRIMARY, epoch, None  # niente nuovo backup

    # ---------- comune ----------
    def list_games(self) -> list[dict]:
        with self._lock:
            games = list(self._games.values())
        return [
            {"game_id": g.game_id, "players": len(g.tokens), "moves": len(g.log),
             "over": g.winner is not None, "role": g.role, "epoch": g.epoch, "peer_id": g.peer_id}
            for g in games
        ]