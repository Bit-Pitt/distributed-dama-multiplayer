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


Promotion = tuple[str, int, int]  # (game_id, nodo da promuovere a primary, nuovo epoch)

# Informazioni che ha sui nodi server worker
class Member:
    def __init__(self, node: NodeInfo, boot_id: str, last_seen: float):
        self.node = node
        self.boot_id = boot_id
        self.last_seen = last_seen
        self.alive = True


class Directory:
    """Vista del leader sul cluster: chi è vivo e, per ogni partita, {primary, backup, epoch}.

    Logica pura (nessuna rete): è stato *derivabile*, si ricostruisce dai report dei worker.
    Non contiene le mosse: quelle stanno solo sul primary e sul suo backup.
    """

    def __init__(self, worker_timeout: float, clock=time.monotonic):
        self._timeout = worker_timeout
        self._clock = clock
        self._lock = threading.Lock()
        self._members: dict[int, Member] = {}
        # game_id -> {primary, backup, epoch, players, moves, over}
        self._games: dict[str, dict] = {}

    # ---------- aggiornamento  dello stato quando riceve i report ----------
    def report(self, node: NodeInfo, boot_id: str, games: list[dict]) -> list[Promotion]:
        """Heartbeat/report di un worker. Restituisce le promozioni da eseguire (riavvio)."""
        promotions: list[Promotion] = []
        with self._lock:
            member = self._members.get(node.id)
            if member is None:
                self._members[node.id] = Member(node, boot_id, self._clock())
            elif member.boot_id != boot_id:
                # stesso id ma processo nuovo: ha perso lo stato, equivale a un guasto
                promotions = self._promote_backups_of(node.id)
                for gid in [g for g, e in self._games.items() if e["primary"] == node.id]:
                    del self._games[gid]  # senza backup vivo la partita è persa
                for e in self._games.values():
                    if e["backup"] == node.id:
                        e["backup"] = None
                self._members[node.id] = Member(node, boot_id, self._clock())
            else:
                member.last_seen = self._clock()
                member.alive = True
            for g in games:
                self._merge(node.id, g)
        return promotions

    
    # helper di  "report()"
    def _merge(self, node_id: int, g: dict) -> None:  # lock già preso
        gid, role, epoch = g["game_id"], g["role"], g["epoch"]
        entry = self._games.get(gid)
        if role == "primary":
            if entry is None or epoch >= entry["epoch"]:  # un primary con epoch vecchio si ignora
                self._games[gid] = {"primary": node_id, "backup": g["peer_id"], "epoch": epoch,
                                    "players": g["players"], "moves": g["moves"], "over": g["over"]}
        elif role == "backup" and entry is None:  # utile quando un nuovo leader ricostruisce la mappa
            self._games[gid] = {"primary": g["peer_id"], "backup": node_id, "epoch": epoch,
                                "players": g["players"], "moves": g["moves"], "over": False}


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

    # ordina al backup di promuoversi se "morto" un mnodo
    def failover(self, dead_id: int) -> list[Promotion]:
        """Un worker è morto: ogni sua partita con backup vivo passa al backup (epoch + 1)."""
        with self._lock:
            return self._promote_backups_of(dead_id)
        
    # helper di "failover()"
    def _promote_backups_of(self, dead_id: int) -> list[Promotion]:  # lock già preso
        out: list[Promotion] = []
        for gid, e in self._games.items():
            b = e["backup"]
            if e["primary"] == dead_id and b is not None and self._alive(b):
                e["primary"], e["backup"], e["epoch"] = b, None, e["epoch"] + 1
                out.append((gid, b, e["epoch"]))
        return out

    # Crea un game assegna primario e secondario
    def add_game(self, game_id: str, primary_id: int, backup_id: int | None) -> None:
        with self._lock:
            self._games[game_id] = {"primary": primary_id, "backup": backup_id, "epoch": 0,
                                    "players": 0, "moves": 0, "over": False}

    # ---------- interrogazione per load balancing----------
    def _alive(self, node_id: int | None) -> bool:  # lock già preso
        m = self._members.get(node_id)
        return m is not None and m.alive
    
    # carico di un nodo  (num partite attive)
    def _load(self, node_id: int) -> int:  # lock già preso
        return sum(1 for e in self._games.values() if e["primary"] == node_id and not e["over"])

    # Policy load balancing  (nodo con minor partite)
    def pick_worker(self) -> NodeInfo:
        """Least Connections: il worker vivo con meno partite attive (a parità, id più basso)."""
        with self._lock:
            alive = [m for m in self._members.values() if m.alive]
            if not alive:
                raise GameError(Code.NO_WORKER, "nessun worker disponibile")
            return min(alive, key=lambda m: (self._load(m.node.id), m.node.id)).node

    def pick_backup(self, primary_id: int) -> NodeInfo | None:
        """Il worker vivo, diverso dal primary, meno carico. None se non ce n'è."""
        with self._lock:
            others = [m for m in self._members.values() if m.alive and m.node.id != primary_id]
            if not others:
                return None
            return min(others, key=lambda m: (self._load(m.node.id), m.node.id)).node
        
    # True se il server conosce questa partita
    def knows(self, game_id: str) -> bool:
        with self._lock:
            return game_id in self._games

    # Restituisce il server che detiene quella partita
    def locate(self, game_id: str) -> NodeInfo:
        """Dove sta il primary della partita."""
        with self._lock:
            entry = self._games.get(game_id)
            if entry is None:
                raise GameError(Code.NO_SUCH_GAME, f"partita inesistente: {game_id}")
            member = self._members.get(entry["primary"])
            if member is None or not member.alive:
                raise GameError(Code.NODE_DOWN, f"il server che ospita {game_id} non risponde")
            return member.node
        
    # Print della lista delle partite tracciate
    def list_games(self) -> list[dict]:
        with self._lock:
            return [{"game_id": g, **e, "alive": self._alive(e["primary"])}
                    for g, e in sorted(self._games.items())]

    # Print dei nodi che riconosce il server
    def members_view(self) -> list[dict]:
        with self._lock:
            return [
                {"id": m.node.id, "alive": m.alive, "load": self._load(m.node.id)}
                for m in sorted(self._members.values(), key=lambda m: m.node.id)
            ]