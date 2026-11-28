"""Client da terminale.

  python -m dama.client.cli status
  python -m dama.client.cli list
  python -m dama.client.cli new
  python -m dama.client.cli join <game_id>
  python -m dama.client.cli watch <game_id>
  (opzione globale: --config path/cluster.json)
"""
from __future__ import annotations

import argparse
import sys

from ..common.config import DEFAULT_CONFIG, load_nodes
from ..common.errors import GameError
from ..engine import Color
from .cluster_client import ClusterClient
from .connection import Connection, ConnectionLost
from .player import play
from .spectator import watch


def _join_and_play(conn: Connection, game_id: str) -> None:
    reply = conn.call("join_game", game_id, idempotent=False)
    print(f"token (non perderlo): {reply['token']}")
    play(conn, game_id, reply["token"], Color(reply["color"]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dama-client")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("list")
    sub.add_parser("new")
    sub.add_parser("join").add_argument("game_id")
    sub.add_parser("watch").add_argument("game_id")
    args = parser.parse_args(argv)

    client = ClusterClient(load_nodes(args.config))
    try:
        if args.cmd == "status":
            st = client.status()
            print(f"leader: nodo {st['node_id']} (term {st['term']})")
            for m in st["members"]:
                print(f"  nodo {m['id']}: {'vivo' if m['alive'] else 'MORTO'}, partite attive={m['load']}")
        elif args.cmd == "list":
            games = client.list_games()
            if not games:
                print("(nessuna partita)")
            for g in games:
                state = "finita" if g["over"] else "in corso"
                where = f"primary={g['primary']} backup={g['backup']} epoch={g['epoch']}"
                where += "" if g["alive"] else " (GIÙ)"
                print(f"{g['game_id']}  {where}  giocatori={g['players']}/2  mosse={g['moves']}  {state}")
        elif args.cmd == "new":
            game_id, worker = client.create_game()
            print(f"partita creata: {game_id} sul nodo {worker.id}  (l'altro giocatore: join {game_id})")
            _join_and_play(client.connect(worker, game_id), game_id)

        elif args.cmd == "join":
            worker = client.locate(args.game_id)
            _join_and_play(client.connect(worker, args.game_id), args.game_id)
        elif args.cmd == "watch":
            worker = client.locate(args.game_id)
            watch(client.connect(worker, args.game_id), args.game_id)
    except (GameError, ConnectionLost) as exc:
        print(f"errore: {exc}")
        return 1
    except (KeyboardInterrupt, EOFError):
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())