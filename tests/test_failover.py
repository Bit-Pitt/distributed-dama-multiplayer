"""Fase 5: primary-backup. Cluster in-process con daemon Pyro veri."""
import pytest

from dama.client.connection import Connection
from dama.common.errors import Code, GameError
from dama.engine import Color
from test_harness import Harness, join_both, wait_for

W, B = Color.WHITE, Color.BLACK


@pytest.fixture
def cluster():
    h = Harness(3)
    h.start_all()
    h.wait_ready()
    yield h
    h.stop_all()


def start_game(cluster):
    """Partita con primary = nodo 1, backup = nodo 2 (leader = 3), giocatori già dentro."""
    client = cluster.client()
    gid, worker = client.create_game()
    assert worker.id == 1
    entry = next(g for g in client.list_games() if g["game_id"] == gid)
    assert (entry["primary"], entry["backup"], entry["epoch"]) == (1, 2, 0)
    conn, tokens = join_both(client, gid, worker, relocate=True)
    return client, gid, conn, tokens


def test_ogni_mossa_e_replicata_sul_backup(cluster):
    client, gid, conn, tokens = start_game(cluster)
    conn.call("make_move", gid, tokens[W], "c3-d4", 0)
    conn.call("make_move", gid, tokens[B], "f6-e5", 1)
    copy = next(g for g in cluster.running[2][0].store.list_games() if g["game_id"] == gid)
    assert (copy["role"], copy["moves"], copy["players"]) == ("backup", 2, 2)


def test_se_il_primary_muore_il_backup_prende_la_partita(cluster):
    client, gid, conn, tokens = start_game(cluster)
    conn.call("make_move", gid, tokens[W], "c3-d4", 0)
    conn.call("make_move", gid, tokens[B], "f6-e5", 1)

    cluster.kill(1)  # il primary cade a metà partita

    # il client non sa niente: la connessione si riallinea da sola e la partita continua
    reply = conn.call("make_move", gid, tokens[W], "d4xf6", 2)
    assert reply["epoch"] == 1 and reply["seq"] == 3
    assert conn.uri == cluster.info(2).worker_uri
    assert conn.call("get_moves_since", gid, 0)["moves"] == ["c3-d4", "f6-e5", "d4xf6"]
    entry = next(g for g in client.list_games() if g["game_id"] == gid)
    assert (entry["primary"], entry["backup"], entry["epoch"]) == (2, None, 1)  # nessun nuovo backup


def test_retry_di_una_mossa_dopo_il_failover_non_si_duplica(cluster):
    client, gid, conn, tokens = start_game(cluster)
    conn.call("make_move", gid, tokens[W], "c3-d4", 0)
    cluster.kill(1)
    # il client non sa se la sua mossa era arrivata (risposta persa): la rimanda identica
    reply = conn.call("make_move", gid, tokens[W], "c3-d4", 0)
    assert reply["seq"] == 1 and reply["epoch"] == 1
    assert conn.call("get_moves_since", gid, 0)["moves"] == ["c3-d4"]


def test_uno_spettatore_segue_il_failover(cluster):
    client, gid, conn, tokens = start_game(cluster)
    spectator = client.connect(client.locate(gid), gid)  # senza token
    conn.call("make_move", gid, tokens[W], "c3-d4", 0)
    assert spectator.call("get_moves_since", gid, 0)["moves"] == ["c3-d4"]
    cluster.kill(1)
    assert spectator.call("get_moves_since", gid, 0)["moves"] == ["c3-d4"]  # stesso log, nuovo server
    assert spectator.uri == cluster.info(2).worker_uri


def test_fencing_un_primary_solo_lento_non_puo_piu_confermare(cluster):
    client, gid, conn, tokens = start_game(cluster)
    cluster.freeze(1)  # nodo 1 vivo ma muto: il leader lo dichiara morto e promuove il 2
    wait_for(lambda: client.locate(gid).id == 2, 10, "backup promosso")

    old = Connection(cluster.info(1).worker_uri)  # chi parla ancora col vecchio primary
    with pytest.raises(GameError) as info:
        old.call("make_move", gid, tokens[W], "c3-d4", 0)
    assert info.value.code == Code.NOT_PRIMARY
    with pytest.raises(GameError) as info:
        old.call("get_moves_since", gid, 0)  # e non serve nemmeno letture vecchie
    assert info.value.code == Code.NOT_PRIMARY

    new = client.connect(client.locate(gid), gid)
    assert new.call("get_moves_since", gid, 0)["moves"] == []  # la mossa rifiutata non esiste
    assert new.call("make_move", gid, tokens[W], "c3-d4", 0)["epoch"] == 1


def test_se_muore_il_backup_il_primary_continua_senza(cluster):
    client, gid, conn, tokens = start_game(cluster)
    cluster.kill(2)
    assert conn.call("make_move", gid, tokens[W], "c3-d4", 0)["seq"] == 1

    def senza_backup():
        return next(g for g in client.list_games() if g["game_id"] == gid)["backup"] is None
    wait_for(senza_backup, 10, "il primary dichiara di non avere più il backup")
    assert conn.call("make_move", gid, tokens[B], "f6-e5", 1)["seq"] == 2