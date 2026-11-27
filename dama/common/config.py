# Questo file si occupa di tradurre le chiamate in uri formattati secondo il formato definito in "cluster.json"
# Definisce nella classe Timing fattori quiali hearbeat rate e timeout per definire un nodo come fallito

from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

WORKER_ID = "worker"      # oggetto Pyro con l'API di gioco (client -> worker)
CLUSTER_ID = "cluster"    # oggetto Pyro con l'API di cluster (elezione, heartbeat, lobby)
COMM_TIMEOUT = 3.0        # secondi, chiamate dei client verso i worker
POLL_INTERVAL = 0.5       # secondi tra due polling
DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "cluster.json"


@dataclass(frozen=True)
class NodeInfo:
    id: int  # l'id più alto vince l'elezione (FloodMax)
    host: str
    port: int
    # vicini nel grafo di FloodMax (vuoto = grafo completo); non viaggia sul filo
    neighbors: tuple[int, ...] = field(default=(), compare=False)

    @property
    def worker_uri(self) -> str:
        return f"PYRO:{WORKER_ID}@{self.host}:{self.port}"

    @property
    def cluster_uri(self) -> str:
        return f"PYRO:{CLUSTER_ID}@{self.host}:{self.port}"

    def to_dict(self) -> dict:
        return {"id": self.id, "host": self.host, "port": self.port}

    @classmethod
    def from_dict(cls, d: dict) -> "NodeInfo":
        return cls(int(d["id"]), d["host"], int(d["port"]))


@dataclass(frozen=True)
class Timing:
    heartbeat_interval: float = 0.5  # ogni quanto ogni nodo fa il suo "tick"
    leader_timeout: float = 2.0      # nessun ack dal leader per tanto -> elezione
    worker_timeout: float = 2.0      # nessun heartbeat da un worker per tanto -> morto
    round_duration: float = 0.5      # durata di un round di FloodMax (> latenza + sfasamento)
    rpc_timeout: float = 1.0         # timeout delle chiamate tra nodi
    leader_check_every: int = 4      # il leader controlla ogni N tick di non essere stato scavalcato


def _adjacency(nodes: list[NodeInfo]) -> dict[int, set[int]]:
    ids = [n.id for n in nodes]
    if not any(n.neighbors for n in nodes):  # nessun vicino dichiarato: grafo completo
        return {i: {j for j in ids if j != i} for i in ids}
    adj: dict[int, set[int]] = {i: set() for i in ids}
    for n in nodes:
        for m in n.neighbors:  # archi non orientati
            adj[n.id].add(m)
            adj[m].add(n.id)
    return adj


def neighbors_of(node: NodeInfo, nodes: list[NodeInfo]) -> list[int]:
    """Vicini di `node` nel grafo su cui gira FloodMax."""
    return sorted(_adjacency(nodes)[node.id])


def diameter(nodes: list[NodeInfo]) -> int:
    """Diametro del grafo = numero di round di FloodMax. Errore se il grafo non è connesso."""
    adj = _adjacency(nodes)
    best = 0
    for src in adj:
        dist = {src: 0}
        queue = deque([src])
        while queue:
            u = queue.popleft()
            for v in adj[u]:
                if v not in dist:
                    dist[v] = dist[u] + 1
                    queue.append(v)
        if len(dist) < len(adj):
            raise ValueError("il grafo dei vicini non è connesso: FloodMax non può funzionare")
        best = max(best, max(dist.values()))
    return best


def load_nodes(path: Path | str = DEFAULT_CONFIG) -> list[NodeInfo]:
    data = json.loads(Path(path).read_text())
    return [
        NodeInfo(int(n["id"]), n["host"], int(n["port"]), tuple(n.get("neighbors", ())))
        for n in data["nodes"]
    ]