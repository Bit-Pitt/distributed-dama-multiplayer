"""Avvio di un nodo server:  python -m dama.server.main [--host H] [--port P]"""

from __future__ import annotations

import argparse

import Pyro5.api

from ..common.config import OBJECT_ID, load_seeds
from .worker import Worker


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()

    seed_host, seed_port = load_seeds()[0]
    host = args.host or seed_host
    port = args.port or seed_port

    daemon = Pyro5.api.Daemon(host=host, port=port)
    uri = daemon.register(Worker(), objectId=OBJECT_ID)
    print(f"Server in ascolto: {uri}")
    daemon.requestLoop()


if __name__ == "__main__":
    main()