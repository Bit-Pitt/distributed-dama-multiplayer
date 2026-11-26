"""Client da terminale.
  Gestisce il menù iniziale del client.

  python -m dama.client.cli list
  python -m dama.client.cli new
  python -m dama.client.cli join <game_id>
  python -m dama.client.cli watch <game_id>
  (opzione globale: --server host:porta)
"""
from __future__ import annotations

import argparse
import sys

from ..common.config import load_seeds, worker_uri
from ..common.errors import GameError
from ..engine import Color
from .connection import Connection, ConnectionLost
from .player import play
from .spectator import watch


def _join_and_play(conn: Connection, game_id: str) -> None:
    reply = conn.call("join_game", game_id, idempotent=False)
    print(f"token (non perderlo): {reply['token']}")
    play(conn, game_id, reply["token"], Color(reply["color"]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dama-client")
    parser.add_argument("--server", help="host:porta (default: primo seed di config/cluster.json)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("new")
    sub.add_parser("join").add_argument("game_id")
    sub.add_parser("watch").add_argument("game_id")
    args = parser.parse_args(argv)

    if args.server:
        host, port_text = args.server.rsplit(":", 1)
        port = int(port_text)
    else:
        host, port = load_seeds()[0]
    conn = Connection(worker_uri(host, port))

    try:
        if args.cmd == "list":
            games = conn.call("list_games")["games"]
            if not games:
                print("(nessuna partita)")
            for g in games:
                state = "finita" if g["over"] else "in corso"
                print(f"{g['game_id']}  giocatori={g['players']}/2  mosse={g['moves']}  {state}")
        elif args.cmd == "new":
            game_id = conn.call("create_game", idempotent=False)["game_id"]
            print(f"partita creata: {game_id}  (l'altro giocatore: join {game_id})")
            _join_and_play(conn, game_id)
        elif args.cmd == "join":
            _join_and_play(conn, args.game_id)
        elif args.cmd == "watch":
            watch(conn, args.game_id)
    except (GameError, ConnectionLost) as exc:
        print(f"errore: {exc}")
        return 1
    except (KeyboardInterrupt, EOFError):
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())