from __future__ import annotations

import Pyro5.api

from ..common import protocol
from ..common.errors import GameError
from .node import Node

# ClusterService è la "porta d'ingresso" di rete (l'interfaccia RPC) di ogni singolo nodo del cluster.
@Pyro5.api.expose
class ClusterService:
    """API di cluster esposta via Pyro: strato sottile sopra Node."""

    def __init__(self, node: Node):
        self._node = node

    def _run(self, fn, *args):
        try:
            return protocol.ok(**fn(*args))
        except GameError as exc:
            return protocol.err(exc.code, str(exc), **exc.data)

    # --- elezione e liveness (nodo <-> nodo) ---
       
    def flood(self, term, uid):
        return self._node.election.handle_flood(term, uid)

    def get_leader(self):
        leader = self._node.leader_info()
        return protocol.ok(leader=leader.to_dict() if leader else None,
                           term=self._node.election.term)
    
    

    # --- worker -> leader ---
    def heartbeat(self, node_id, boot_id, games):
        return self._run(self._node.handle_heartbeat, node_id, boot_id, games)

    # --- leader -> worker ---
    def report(self):
        return protocol.ok(**self._node.report())

    def host_game(self, game_id, backup_id):
        return self._run(self._node.host_game, game_id, backup_id)

    def install_snapshot(self, snapshot):
        return self._run(self._node.install_snapshot, snapshot)

    def promote(self, game_id, epoch):
        return self._run(self._node.promote, game_id, epoch)

    # --- client -> leader (lobby) ---
    def create_game(self):
        return self._run(self._node.create_game)

    def locate_game(self, game_id):
        return self._run(self._node.locate_game, game_id)

    def list_games(self):
        return self._run(self._node.list_games)

    # --- debug ---
    def status(self):
        return protocol.ok(**self._node.status())