"""Server Pyro vero (in un thread) + client vero, sulla loopback."""
import random
import threading

import Pyro5.api
import pytest

from dama.client.connection import Connection
from dama.client.replica import Replica
from dama.common.config import OBJECT_ID
from dama.common.errors import Code, GameError
from dama.engine import Color, legal_moves, move_to_str, winner
from dama.server.worker import Worker


@pytest.fixture
def conn():
    daemon = Pyro5.api.Daemon(host="127.0.0.1", port=0)
    uri = daemon.register(Worker(), objectId=OBJECT_ID)
    threading.Thread(target=daemon.requestLoop, daemon=True).start()
    yield Connection(str(uri))
    daemon.shutdown()
    daemon.close()


def new_game(conn):
    gid = conn.call("create_game", idempotent=False)["game_id"]
    tokens = {}
    for _ in range(2):
        r = conn.call("join_game", gid, idempotent=False)
        tokens[Color(r["color"])] = r["token"]
    return gid, tokens


def test_partita_con_bot_e_spettatore(conn):
    gid, tokens = new_game(conn)
    player, spectator = Replica(conn, gid), Replica(conn, gid)
    rng = random.Random(1)
    for _ in range(120):
        player.sync()
        if winner(player.state) is not None:
            break
        move = rng.choice(legal_moves(player.state))
        conn.call("make_move", gid, tokens[player.state.turn], move_to_str(move), len(player.log))
    player.sync()
    if winner(player.state) is None:
        conn.call("resign", gid, tokens[Color.BLACK])
    spectator.sync()
    assert spectator.log == conn.call("get_moves_since", gid, 0)["moves"]
    assert winner(spectator.state) is not None


def test_spettatore_non_puo_muovere(conn):
    gid, _ = new_game(conn)
    with pytest.raises(GameError) as info:
        conn.call("make_move", gid, "token-finto", "c3-d4", 0)
    assert info.value.code == Code.BAD_TOKEN


def test_retry_sul_filo_non_duplica(conn):
    gid, tokens = new_game(conn)
    for _ in range(3):
        conn.call("make_move", gid, tokens[Color.WHITE], "c3-d4", 0)
    assert conn.call("get_moves_since", gid, 0)["moves"] == ["c3-d4"]