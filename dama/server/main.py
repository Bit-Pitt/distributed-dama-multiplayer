
"""Avvio di un nodo:  python -m dama.server.main --id N [--config path]"""
from __future__ import annotations

import argparse

import Pyro5.api

from ..common.config import CLUSTER_ID, DEFAULT_CONFIG, WORKER_ID, load_nodes
from .node import Node
from .service import ClusterService
from .worker import Worker


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", type=int, required=True, help="id del nodo in cluster.json")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    args = parser.parse_args()

    nodes = load_nodes(args.config)
    me = next(n for n in nodes if n.id == args.id)

    node = Node(me, nodes, log=lambda m: print(f"[nodo {me.id}] {m}", flush=True))
    daemon = Pyro5.api.Daemon(host=me.host, port=me.port)
    daemon.register(Worker(node.store), objectId=WORKER_ID)
    daemon.register(ClusterService(node), objectId=CLUSTER_ID)
    print(f"[nodo {me.id}] in ascolto su {me.host}:{me.port}", flush=True)
    node.start()
    try:
        daemon.requestLoop()
    finally:
        node.stop()


if __name__ == "__main__":
    main()