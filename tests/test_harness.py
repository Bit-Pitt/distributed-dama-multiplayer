"""Cluster in-process: più Node con daemon Pyro veri, ognuno su una porta loopback."""
import socket
import threading
import time

import Pyro5.api

from dama.client.cluster_client import ClusterClient
from dama.common.config import CLUSTER_ID, WORKER_ID, NodeInfo, Timing
from dama.server.node import Node
from dama.server.service import ClusterService
from dama.server.worker import Worker


FAST = Timing(heartbeat_interval=0.1, leader_timeout=0.6, worker_timeout=0.6,
              round_duration=0.25, rpc_timeout=0.5, leader_check_every=5)


def free_ports(n):
    socks = [socket.socket() for _ in range(n)]
    for s in socks:
        s.bind(("127.0.0.1", 0))
    ports = [s.getsockname()[1] for s in socks]
    for s in socks:
        s.close()
    return ports


def wait_for(cond, timeout=10.0, what="condizione"):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return
        time.sleep(0.05)
    raise AssertionError(f"timeout in attesa di: {what}")


class Harness:
    def __init__(self, n=3, timing=FAST, neighbors=None):
        """`neighbors`: dict id -> tuple di id (grafo di FloodMax). None = grafo completo."""
        self.timing = timing
        neighbors = neighbors or {}
        self.nodes = [NodeInfo(i + 1, "127.0.0.1", p, tuple(neighbors.get(i + 1, ())))
                      for i, p in enumerate(free_ports(n))]
        self.running = {}  # id -> (Node, Daemon)
        self.errors = []   # eccezioni inattese dei monitor, raccolte alla chiusura di ogni nodo


    def info(self, node_id):
        return next(n for n in self.nodes if n.id == node_id)

    def _build(self, node_id):
        info = self.info(node_id)
        node = Node(info, self.nodes, self.timing)
        daemon = Pyro5.api.Daemon(host=info.host, port=info.port)
        daemon.register(Worker(node.store), objectId=WORKER_ID)
        daemon.register(ClusterService(node), objectId=CLUSTER_ID)
        threading.Thread(target=daemon.requestLoop, daemon=True).start()
        self.running[node_id] = (node, daemon)
        return node

    def start(self, node_id):
        self._build(node_id).start()

    def start_all(self):
        """Prima tutti i daemon in ascolto, poi tutti i monitor: avvio simultaneo."""
        built = [self._build(n.id) for n in self.nodes]
        for node in built:
            node.start()

    def kill(self, node_id):
        """Simula un crash: il nodo smette di rispondere di colpo."""
        node, daemon = self.running.pop(node_id)
        self.errors.extend(node._monitor.errors)
        node.stop()
        daemon.shutdown()
        daemon.close()

    def stop_all(self):
        for node_id in list(self.running):
            self.kill(node_id)
        assert not self.errors, f"eccezione inattesa in un monitor:\n{self.errors[0]}"

    def leaders(self):
        return {i: node.election.leader_id for i, (node, _) in self.running.items()}

    def agreed_leader(self):
        ids = set(self.leaders().values())
        if len(ids) == 1:
            (leader,) = ids
            if leader in self.running:
                return leader
        return None

    def wait_ready(self, timeout=10.0):
        """Tutti d'accordo su un leader vivo, e il leader conosce tutti i worker vivi."""
        def ready():
            leader = self.agreed_leader()
            if leader is None:
                return False
            directory = self.running[leader][0].directory
            if directory is None:
                return False
            alive = {m["id"] for m in directory.members_view() if m["alive"]}
            return alive == set(self.running)
        wait_for(ready, timeout, "cluster pronto (leader condiviso e worker registrati)")
        return self.agreed_leader()

    def client(self):
        return ClusterClient(self.nodes, leader_wait=6.0)

    def games_per_node(self, role="primary"):
        return {i: sum(1 for g in node.store.list_games() if g["role"] == role)
                for i, (node, _) in self.running.items()}

    def freeze(self, node_id):
        """Simula un nodo LENTO, non morto: smette di mandare heartbeat ma risponde alle chiamate."""
        self.running[node_id][0]._monitor.stop()


def join_both(client, game_id, worker, relocate=False):
    """Fa entrare i due giocatori. Con relocate=True la connessione segue la partita dopo un failover."""
    from dama.engine import Color
    conn = client.connect(worker, game_id if relocate else None)
    tokens = {}
    for _ in range(2):
        r = conn.call("join_game", game_id, idempotent=False)
        tokens[Color(r["color"])] = r["token"]
    return conn, tokens