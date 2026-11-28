import random

import pytest

from dama.common import rpc
from dama.common.errors import Code, GameError
from dama.client.replica import Replica
from dama.engine import Color, legal_moves, move_to_str, winner

from test_harness import Harness, join_both, wait_for

@pytest.fixture
def cluster():
    h = Harness(3)
    h.start_all()
    h.wait_ready()
    yield h
    h.stop_all()


def join_both(client, game_id, worker):
    conn = client.connect(worker)
    tokens = {}
    for _ in range(2):
        r = conn.call("join_game", game_id, idempotent=False)
        tokens[Color(r["color"])] = r["token"]
    return conn, tokens


# ---------------- elezione ----------------
def test_elegge_il_nodo_con_id_piu_alto(cluster):
    assert cluster.agreed_leader() == 3
    assert {n.election.term for n, _ in cluster.running.values()} == {1}


def test_crash_del_leader_rielegge_il_piu_alto_tra_i_vivi(cluster):
    cluster.kill(3)
    wait_for(lambda: cluster.agreed_leader() == 2, 10, "nuovo leader = nodo 2")
    assert all(n.election.term >= 2 for n, _ in cluster.running.values())
    cluster.kill(2)
    wait_for(lambda: cluster.agreed_leader() == 1, 10, "nuovo leader = nodo 1")


def test_nodo_che_rientra_adotta_il_leader_esistente(cluster):
    cluster.kill(3)
    wait_for(lambda: cluster.agreed_leader() == 2, 10, "leader 2")
    cluster.start(3)  # id più alto, ma niente preemption
    cluster.wait_ready()
    assert cluster.agreed_leader() == 2


def test_non_leader_risponde_con_redirect(cluster):
    reply = rpc.call(cluster.info(1).cluster_uri, "create_game", timeout=1.0)
    assert reply["ok"] is False and reply["error"] == Code.NOT_LEADER
    assert reply["leader"]["id"] == 3


# ---------------- bilanciamento ----------------
def test_least_connections_distribuisce_le_partite(cluster):
    client = cluster.client()
    for _ in range(6):
        client.create_game()
    assert cluster.games_per_node() == {1: 2, 2: 2, 3: 2}
    assert cluster.games_per_node("backup") == {1: 2, 2: 2, 3: 2}  # anche le copie sono bilanciate



# ---------------- gioco attraverso il cluster ----------------
def test_partita_con_bot_e_spettatore(cluster):
    client = cluster.client()
    gid, worker = client.create_game()
    conn, tokens = join_both(client, gid, worker)
    spectator = Replica(client.connect(client.locate(gid)), gid)  # chi guarda passa dal leader
    player = Replica(conn, gid)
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
    assert any(g["game_id"] == gid for g in client.list_games())


def test_spettatore_non_puo_muovere_e_retry_non_duplica(cluster):
    client = cluster.client()
    gid, worker = client.create_game()
    conn, tokens = join_both(client, gid, worker)
    with pytest.raises(GameError) as info:
        conn.call("make_move", gid, "token-finto", "c3-d4", 0)
    assert info.value.code == Code.BAD_TOKEN
    for _ in range(3):
        conn.call("make_move", gid, tokens[Color.WHITE], "c3-d4", 0)
    assert conn.call("get_moves_since", gid, 0)["moves"] == ["c3-d4"]

def test_crash_di_un_worker_non_riceve_piu_partite(cluster):
    client = cluster.client()
    gid, worker = client.create_game()
    assert worker.id == 1
    cluster.kill(1)
    leader = cluster.running[3][0]

    def reported_down():
        return any(m["id"] == 1 and not m["alive"] for m in leader.directory.members_view())
    wait_for(reported_down, 10, "leader dichiara morto il nodo 1")
    created = [client.create_game() for _ in range(4)]
    assert {w.id for _, w in created} <= {2, 3}
    assert {g["backup"] for g in client.list_games() if g["game_id"] != gid} <= {2, 3}


def test_senza_backup_vivo_la_partita_resta_giu(cluster):
    client = cluster.client()
    gid, worker = client.create_game()
    assert worker.id == 1  # backup = nodo 2
    leader = cluster.running[3][0]

    def down(node_id):
        return lambda: any(m["id"] == node_id and not m["alive"] for m in leader.directory.members_view())
    cluster.kill(2)
    wait_for(down(2), 10, "nodo 2 morto")
    cluster.kill(1)
    wait_for(down(1), 10, "nodo 1 morto")
    with pytest.raises(GameError) as info:
        client.locate(gid)
    assert info.value.code == Code.NODE_DOWN


def test_riavvio_del_primary_il_backup_prende_la_partita(cluster):
    client = cluster.client()
    gid, worker = client.create_game()
    assert worker.id == 1
    cluster.kill(1)
    cluster.start(1)  # stesso id, nuovo boot_id, stato perso

    def promossa():
        try:
            return client.locate(gid).id == 2
        except GameError:
            return False
    wait_for(promossa, 10, "il backup (nodo 2) è diventato primary")