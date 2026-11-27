from __future__ import annotations

import threading
import time

from ..common.config import NodeInfo
from ..common.errors import Code, GameError

''' 
    Qui la logica che implementa la vista del leader, logica pura senza rete

    Il server stesso ha più thread per ad esempio rispondere a diverse richieste in simultanea:
    - per evitare race condition su Directory usi direttamente un lock interno della classe.
'''

# Informazioni che ha sui nodi server worker
class Member:
    def __init__(self, node: NodeInfo, boot_id: str, last_seen: float):
        self.node = node
        self.boot_id = boot_id
        self.last_seen = last_seen
        self.alive = True


class Directory:
    """Vista del leader sul cluster: chi è vivo, quante partite ha, dove sta ogni partita.
        Permette il load balancing

    Logica pura (nessuna rete): è stato *derivabile*, si ricostruisce dai report dei worker (hearbeat).
    """

    def __init__(self, worker_timeout: float, clock=time.monotonic):
        self._timeout = worker_timeout
        self._clock = clock
        self._lock = threading.Lock()       #necessario perchè multithread il leader
        self._members: dict[int, Member] = {}
        self._games: dict[str, dict] = {}  # game_id -> {node_id, players, moves, over}

    # ---------- aggiornamento dello stato quando riceve i report ----------
    def report(self, node: NodeInfo, boot_id: str, games: list[dict]) -> None:
        """Heartbeat/report di un worker: lo (ri)registra e aggiorna le sue partite."""
        with self._lock:
            member = self._members.get(node.id)
            if member is None or member.boot_id != boot_id:
                # nodo nuovo o riavviato (stato perso): dimentica le sue vecchie partite e sovrascrivi con il suo attuale stato
                self._games = {g: e for g, e in self._games.items() if e["node_id"] != node.id}
                self._members[node.id] = Member(node, boot_id, self._clock())
            else:
                member.last_seen = self._clock()
                member.alive = True
            for g in games:         #aggiorna lo stato delle partite del nodo con il suo stato
                self._games[g["game_id"]] = {
                    "node_id": node.id, "players": g["players"],
                    "moves": g["moves"], "over": g["over"],
                }

    # Funzione che controlla se un worker non risponde da "timeout" time, in tal caso viene considerato morto
    def sweep(self) -> list[int]:
        """Marca morti i worker senza heartbeat recente. Restituisce quelli appena morti."""
        now = self._clock()
        died = []
        with self._lock:
            for m in self._members.values():
                if m.alive and now - m.last_seen > self._timeout:
                    m.alive = False
                    died.append(m.node.id)
        return died

    # segna nodo "node_id" come morto
    def mark_down(self, node_id: int) -> None:
        with self._lock:
            if node_id in self._members:
                self._members[node_id].alive = False

    # Crea game vuoto e assegna da un nodo 
    def add_game(self, game_id: str, node_id: int) -> None:
        with self._lock:
            self._games[game_id] = {"node_id": node_id, "players": 0, "moves": 0, "over": False}

    # ---------- interrogazione per load balancing ----------
    # restituisce il numero di partite attualmente in corso su uno specifico nodo worker.
    def _load(self, node_id: int) -> int:  # con il lock già preso
        return sum(1 for e in self._games.values() if e["node_id"] == node_id and not e["over"])

    def pick_worker(self) -> NodeInfo:
        """Least Connections: il worker vivo con meno partite attive (a parità, id più basso)."""
        with self._lock:
            alive = [m for m in self._members.values() if m.alive]
            if not alive:
                raise GameError(Code.NO_WORKER, "nessun worker disponibile")
            return min(alive, key=lambda m: (self._load(m.node.id), m.node.id)).node
        
    # True se il server conosce questa partita
    def knows(self, game_id: str) -> bool:
        with self._lock:
            return game_id in self._games
        
    # Restituisce il server che detiene quella partita
    def locate(self, game_id: str) -> NodeInfo:
        with self._lock:
            entry = self._games.get(game_id)
            if entry is None:
                raise GameError(Code.NO_SUCH_GAME, f"partita inesistente: {game_id}")
            member = self._members.get(entry["node_id"])
            if member is None or not member.alive:
                raise GameError(Code.NODE_DOWN, f"il server che ospita {game_id} non risponde")
            return member.node

    # Print della lista delle partite tracciate 
    def list_games(self) -> list[dict]:
        with self._lock:
            return [
                {"game_id": g, **e, "alive": self._members[e["node_id"]].alive}
                for g, e in sorted(self._games.items())
            ]
    # mostra nodi worker seconda la vista del server Leader
    def members_view(self) -> list[dict]:
        with self._lock:
            return [
                {"id": m.node.id, "alive": m.alive, "load": self._load(m.node.id)}
                for m in sorted(self._members.values(), key=lambda m: m.node.id)
            ]