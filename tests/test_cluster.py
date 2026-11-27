import random

import pytest

from dama.common import rpc
from dama.common.errors import Code, GameError
from dama.client.replica import Replica
from dama.engine import Color, legal_moves, move_to_str, winner
from test_harness import Harness, wait_for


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


# ---------------- guasti ----------------
def test_crash_del_leader_non_interrompe_le_partite_e_la_mappa_si_ricostruisce(cluster):
    client = cluster.client()
    gid, worker = client.create_game()
    assert worker.id == 1  # primo assegnamento: parità, vince l'id più basso
    conn, tokens = join_both(client, gid, worker)
    conn.call("make_move", gid, tokens[Color.WHITE], "c3-d4", 0)

    cluster.kill(3)  # il leader cade
    # piano dati indipendente dal leader: si continua a giocare subito
    conn.call("make_move", gid, tokens[Color.BLACK], "f6-e5", 1)

    wait_for(lambda: cluster.agreed_leader() == 2, 10, "nuovo leader")
    # il nuovo leader ricostruisce la mappa interrogando i worker
    fresh = cluster.client()
    assert fresh.locate(gid).id == 1
    assert [g["game_id"] for g in fresh.list_games()] == [gid]


def test_crash_di_un_worker_la_partita_risulta_giu_e_non_riceve_nuove_partite(cluster):
    client = cluster.client()
    gid, worker = client.create_game()
    assert worker.id == 1
    cluster.kill(1)
    leader = cluster.running[3][0]

    def reported_down():
        return any(m["id"] == 1 and not m["alive"] for m in leader.directory.members_view())
    wait_for(reported_down, 10, "leader dichiara morto il nodo 1")
    with pytest.raises(GameError) as info:
        client.locate(gid)
    assert info.value.code == Code.NODE_DOWN
    created_on = {client.create_game()[1].id for _ in range(4)}
    assert created_on <= {2, 3}


def test_riavvio_di_un_worker_dimentica_le_sue_partite(cluster):
    client = cluster.client()
    gid, worker = client.create_game()
    assert worker.id == 1
    cluster.kill(1)
    cluster.start(1)  # stesso id, nuovo boot_id, stato perso

    def dimenticata():  # finché non arriva il primo heartbeat del nuovo processo la vista è vecchia
        try:
            client.locate(gid)
            return False
        except GameError as exc:
            return exc.code == Code.NO_SUCH_GAME
    wait_for(dimenticata, 10, "il leader dimentica la partita del nodo riavviato")