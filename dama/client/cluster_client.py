from __future__ import annotations

import time

from ..common import protocol, rpc
from ..common.config import COMM_TIMEOUT, NodeInfo
from ..common.errors import Code, GameError
from .connection import Connection, ConnectionLost


class ClusterClient:
    """Parla con il leader (lobby) e restituisce le connessioni ai worker (gioco).

    Conosce solo i seed (cluster.json): chiede a uno qualunque chi è il leader e
    lo ricontatta se cambia. 
    Il traffico di gioco NON passa dal leader!
    """

    def __init__(self, nodes: list[NodeInfo], leader_wait: float = 8.0):
        self.nodes = nodes
        self.leader_wait = leader_wait  # quanto aspettare un leader (es. durante un'elezione)
        self._leader: NodeInfo | None = None

    def _find_leader(self) -> NodeInfo | None:
        for node in self.nodes:
            try:
                reply = rpc.call(node.cluster_uri, "get_leader", timeout=COMM_TIMEOUT)
            except rpc.Unreachable:
                continue
            if reply["leader"] is not None:
                return NodeInfo.from_dict(reply["leader"])
        return None

    def _leader_call(self, method: str, *args) -> dict:
        deadline = time.monotonic() + self.leader_wait
        last = "nessun leader"
        while True:
            if self._leader is None:
                self._leader = self._find_leader()
            if self._leader is not None:
                try:
                    reply = rpc.call(self._leader.cluster_uri, method, *args, timeout=COMM_TIMEOUT)
                    return protocol.unwrap(reply)
                except rpc.Unreachable as exc:
                    last = str(exc)
                    self._leader = None
                except GameError as exc:
                    if exc.code != Code.NOT_LEADER:
                        raise
                    hint = exc.data.get("leader")
                    self._leader = NodeInfo.from_dict(hint) if hint else None
                    last = "il nodo contattato non è il leader"
            if time.monotonic() >= deadline:
                raise ConnectionLost(f"leader non raggiungibile ({last})")
            time.sleep(0.4)

    # ---------- lobby ----------  (Leader_call si occupa di trovare il leader e chiedere creazione del game)
    def create_game(self) -> tuple[str, NodeInfo]:
        # Un retry dopo una risposta persa può lasciare una partita orfana: innocuo.
        reply = self._leader_call("create_game")
        return reply["game_id"], NodeInfo.from_dict(reply["worker"])

    def locate(self, game_id: str) -> NodeInfo:
        return NodeInfo.from_dict(self._leader_call("locate_game", game_id)["worker"])

    def list_games(self) -> list[dict]:
        return self._leader_call("list_games")["games"]

    def status(self) -> dict:
        return self._leader_call("status")

    # ---------- gioco ----------
    def connect(self, worker: NodeInfo, game_id: str | None = None) -> Connection:
        """Connessione a un worker. Con `game_id`, se la partita cambia server la segue da sola."""
        relocate = (lambda: self.locate(game_id).worker_uri) if game_id else None
        return Connection(worker.worker_uri, relocate=relocate)