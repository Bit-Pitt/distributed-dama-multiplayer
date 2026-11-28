from __future__ import annotations

import secrets
import threading
import time
from typing import Callable

from ..common import rpc
from ..common.config import NodeInfo, Timing, diameter, neighbors_of
from ..common.errors import Code, GameError
from .election import FloodMax
from .game_store import GameStore
from .heartbeat import Monitor
from .leader import Directory

'''
    Ogni server è un oggetto "Node", il leader avrà a disposizione la Directory
'''

class Node:
    """Un server del cluster: ospita partite (worker) e, se eletto, fa da leader."""

    def __init__(self, me: NodeInfo, nodes: list[NodeInfo], timing: Timing | None = None,
                 store: GameStore | None = None, log: Callable[[str], None] | None = None):
        self.me = me
        self.peers = {n.id: n for n in nodes if n.id != me.id}
        self.timing = timing or Timing()
        self.store = store or GameStore()
        self.store.node_id = me.id
        self.store.replicate = self._replicate  # la replica sul backup passa da qui
        self.boot_id = secrets.token_hex(4)  # cambia a ogni avvio: rivela i riavvii
        self._emit = log or (lambda m: None)
        self.directory: Directory | None = None  # solo mentre sono leader
        self._dir_lock = threading.Lock()
        self._last_ack = time.monotonic()
        self._ticks = 0
        self.election = FloodMax(me.id, list(self.peers), neighbors_of(me, nodes), diameter(nodes),
                                 self._call_peer, self.timing, self._on_leader_change, self._log)
        self._monitor = Monitor(self)

    # ---------- ciclo di vita ----------
    def start(self) -> None:
        self._monitor.start()

    def stop(self) -> None:
        self.election.stop()
        self._monitor.stop()

    def _log(self, msg: str) -> None:
        self._emit(msg)

    # ---------- utilità ----------
    def _call_peer(self, node_id: int, method: str, *args) -> dict:
        return rpc.call(self.peers[node_id].cluster_uri, method, *args,
                        timeout=self.timing.rpc_timeout)

    @property
    def is_leader(self) -> bool:
        return self.election.leader_id == self.me.id

    def leader_info(self) -> NodeInfo | None:
        lid = self.election.leader_id
        if lid is None:
            return None
        return self.me if lid == self.me.id else self.peers.get(lid)

    def _require_leader(self) -> Directory:
        with self._dir_lock:
            directory = self.directory
        if not self.is_leader or directory is None:
            leader = self.leader_info()
            raise GameError(Code.NOT_LEADER, "questo nodo non è il leader",
                            leader=leader.to_dict() if leader else None)
        return directory

    # ---------- cambio di leader ----------
    def _on_leader_change(self, leader_id: int, term: int) -> None:
        self._last_ack = time.monotonic()
        if leader_id == self.me.id:
            if self.directory is not None:  # rieletto: la mia vista del cluster è ancora valida
                return
            directory = Directory(self.timing.worker_timeout)
            directory.report(self.me, self.boot_id, self.store.list_games())
            with self._dir_lock:
                self.directory = directory
            threading.Thread(target=self._rebuild_directory, args=(directory,), daemon=True).start()
        else:
            with self._dir_lock:
                self.directory = None

    def _rebuild_directory(self, directory: Directory) -> None:
        """Nuovo leader: chiede ai worker che partite hanno (la mappa non è replicata)."""
        for pid, peer in self.peers.items():
            try:
                reply = self._call_peer(pid, "report")
            except rpc.Unreachable:
                continue
            if self.directory is directory:
                self._deliver(directory, directory.report(peer, reply["boot_id"], reply["games"]))

    # ---------- tick periodici (chiamati dal Monitor) ----------
    def leader_tick(self) -> None:
        directory = self.directory
        if directory is None:
            return
        directory.report(self.me, self.boot_id, self.store.list_games())
        for node_id in directory.sweep():
            self._log(f"worker {node_id} dichiarato morto")
            self._deliver(directory, directory.failover(node_id))
        self._ticks += 1
        if self._ticks % self.timing.leader_check_every == 0:
            self.election.check_superseded()

    def worker_tick(self) -> None:
        leader = self.leader_info()
        reply = None
        if leader is not None:
            try:
                reply = rpc.call(leader.cluster_uri, "heartbeat", self.me.id, self.boot_id,
                                 self.store.list_games(), timeout=self.timing.rpc_timeout)
            except rpc.Unreachable:
                reply = None
        if reply is not None and reply["ok"]:
            self._last_ack = time.monotonic()
            self.election.adopt(reply["leader_id"], reply["term"])  # recupera eventuali elezioni perse
            return
        if time.monotonic() - self._last_ack > self.timing.leader_timeout:
            self._log("leader non risponde")
            self.election.run_election()

    # ---------- API per i peer (worker <-> leader) ----------
    def handle_heartbeat(self, node_id: int, boot_id: str, games: list[dict]) -> dict:
        directory = self._require_leader()
        peer = self.peers.get(node_id)
        if peer is None:
            raise GameError(Code.UNKNOWN_NODE, f"nodo sconosciuto: {node_id}")
        self._deliver(directory, directory.report(peer, boot_id, games))
        return {"leader_id": self.me.id, "term": self.election.term}

    def report(self) -> dict:
        return {"boot_id": self.boot_id, "games": self.store.list_games()}

    def host_game(self, game_id: str, backup_id: int | None) -> dict:
        """Il leader mi assegna una partita come primary. Rispondo con il backup effettivo."""
        self.store.create_game(game_id, backup_id)
        return {"backup_id": self.store.peer_of(game_id)}

    def install_snapshot(self, snapshot: dict) -> dict:
        """Sono il backup: il primary mi manda lo stato della partita."""
        self.store.install_snapshot(snapshot)
        return {}

    def promote(self, game_id: str, epoch: int) -> dict:
        """Il leader mi promuove a primary (epoch + 1)."""
        self.store.promote(game_id, epoch)
        return {}

    # ---------- replica e failover ----------
    def _replicate(self, peer_id: int, snapshot: dict) -> str:
        """Replica sincrona di una partita sul suo backup: "ok" | "down" | "stale"."""
        try:
            reply = self._call_peer(peer_id, "install_snapshot", snapshot)
        except rpc.Unreachable:
            return "down"
        return "ok" if reply["ok"] else "stale"

    def _deliver(self, directory: Directory, promotions: list) -> None:
        """Esegue le promozioni decise dalla directory (backup -> primary)."""
        for game_id, new_primary, epoch in promotions:
            try:
                if new_primary == self.me.id:
                    self.store.promote(game_id, epoch)
                else:
                    reply = self._call_peer(new_primary, "promote", game_id, epoch)
                    if not reply["ok"]:
                        self._log(f"promozione di {game_id} rifiutata: {reply['message']}")
                        continue
            except rpc.Unreachable:
                directory.mark_down(new_primary)  # anche il backup è giù: partita persa
                continue
            except GameError as exc:
                self._log(f"promozione di {game_id} rifiutata: {exc}")
                continue
            self._log(f"partita {game_id}: nodo {new_primary} promosso primary (epoch {epoch})")

    # ---------- API lobby (client -> leader) ----------
    def create_game(self) -> dict:
        directory = self._require_leader()
        game_id = secrets.token_hex(3)
        while directory.knows(game_id):
            game_id = secrets.token_hex(3)
        for _ in range(len(self.peers) + 1):
            target = directory.pick_worker()  # Least Connections
            backup = directory.pick_backup(target.id)
            wanted = backup.id if backup else None
            try:
                if target.id == self.me.id:
                    backup_id = self.host_game(game_id, wanted)["backup_id"]
                else:
                    backup_id = self._call_peer(target.id, "host_game", game_id, wanted)["backup_id"]
            except rpc.Unreachable:
                directory.mark_down(target.id)
                continue
            directory.add_game(game_id, target.id, backup_id)
            self._log(f"partita {game_id}: primary nodo {target.id}, backup {backup_id}")
            return {"game_id": game_id, "worker": target.to_dict()}
        raise GameError(Code.NO_WORKER, "nessun worker disponibile")

    def locate_game(self, game_id: str) -> dict:
        return {"worker": self._require_leader().locate(game_id).to_dict()}

    def list_games(self) -> dict:
        return {"games": self._require_leader().list_games()}

    # ---------- debug ----------
    def status(self) -> dict:
        directory = self.directory if self.is_leader else None
        return {
            "node_id": self.me.id,
            "leader_id": self.election.leader_id,
            "term": self.election.term,
            "members": directory.members_view() if directory else None,
        }