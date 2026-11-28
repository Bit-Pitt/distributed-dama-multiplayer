import pytest

from dama.common.errors import Code, GameError
from dama.server.game_store import GameStore


@pytest.fixture
def setup():
    store = GameStore()
    gid = store.create_game()
    w = store.join_game(gid)["token"]
    b = store.join_game(gid)["token"]
    return store, gid, w, b


def code_of(fn, *args):
    with pytest.raises(GameError) as info:
        fn(*args)
    return info.value.code


def test_join_assegna_colori_e_si_riempie():
    store = GameStore()
    gid = store.create_game()
    assert store.join_game(gid)["color"] == "w"
    assert store.join_game(gid)["color"] == "b"
    assert code_of(store.join_game, gid) == Code.GAME_FULL
    assert code_of(store.join_game, "nope") == Code.NO_SUCH_GAME


def test_mosse_e_log(setup):
    store, gid, w, b = setup
    assert store.make_move(gid, w, "c3-d4", 0)["seq"] == 1
    assert store.make_move(gid, b, "f6-e5", 1)["seq"] == 2
    r = store.get_moves_since(gid, 1)
    assert r["moves"] == ["f6-e5"] and r["seq"] == 2 and r["epoch"] == 0


def test_retry_idempotente(setup):
    store, gid, w, b = setup
    store.make_move(gid, w, "c3-d4", 0)
    assert store.make_move(gid, w, "C3-D4", 0)["seq"] == 1  # stesso seq, stessa mossa: ok
    assert store.get_moves_since(gid, 0)["moves"] == ["c3-d4"]  # applicata una volta sola


def test_conflitto_e_seq_errato(setup):
    store, gid, w, b = setup
    store.make_move(gid, w, "c3-d4", 0)
    assert code_of(store.make_move, gid, w, "e3-f4", 0) == Code.CONFLICT  # altra mossa allo stesso seq
    assert code_of(store.make_move, gid, b, "c3-d4", 0) == Code.CONFLICT  # stesso testo ma altro giocatore
    assert code_of(store.make_move, gid, b, "f6-e5", 5) == Code.BAD_SEQ
    assert code_of(store.make_move, gid, b, "f6-e5", -1) == Code.BAD_SEQ


def test_turno_token_e_mossa_illegale(setup):
    store, gid, w, b = setup
    assert code_of(store.make_move, gid, b, "f6-e5", 0) == Code.NOT_YOUR_TURN
    assert code_of(store.make_move, gid, "falso", "c3-d4", 0) == Code.BAD_TOKEN  # es. spettatore
    assert code_of(store.make_move, gid, w, "a3-a4", 0) == Code.ILLEGAL_MOVE
    assert store.get_moves_since(gid, 0)["moves"] == []  # niente nel log


def test_resa_idempotente_e_fine_partita(setup):
    store, gid, w, b = setup
    store.make_move(gid, w, "c3-d4", 0)
    r = store.resign(gid, w)
    assert r["over"] and r["winner"] == "b"
    assert store.resign(gid, w)["seq"] == 2  # retry: ok, una sola voce nel log
    assert code_of(store.resign, gid, b) == Code.GAME_OVER
    assert code_of(store.make_move, gid, b, "f6-e5", 2) == Code.GAME_OVER
    assert store.make_move(gid, w, "c3-d4", 0)["over"]  # retry di una mossa vecchia resta ok
    assert store.get_moves_since(gid, 0)["moves"] == ["c3-d4", "resign:w"]


def test_list_games(setup):
    store, gid, w, b = setup
    assert store.list_games() == [{"game_id": gid, "players": 2, "moves": 0, "over": False,
                                   "role": "primary", "epoch": 0, "peer_id": None}]


# ---------------- replica primary -> backup (senza rete: replicate finto) ----------------
from dama.server.game_store import FENCED  # noqa: E402


@pytest.fixture
def pair():
    """Due store collegati direttamente: A è il primary, B il backup."""
    a, b = GameStore(node_id=1), GameStore(node_id=2)

    def replicate(peer, snap):  # come Node._replicate: l'errore del backup diventa "stale"
        try:
            b.install_snapshot(snap)
        except GameError:
            return "stale"
        return "ok"
    a.replicate = replicate
    gid = a.create_game("g1", backup_id=2)
    return a, b, gid


def test_la_replica_e_sincrona_e_include_i_token(pair):
    a, b, gid = pair
    assert b.list_games()[0]["role"] == "backup"           # copia iniziale alla creazione
    w = a.join_game(gid)["token"]
    a.join_game(gid)
    a.make_move(gid, w, "c3-d4", 0)
    copy = b.list_games()[0]
    assert (copy["moves"], copy["players"], copy["peer_id"]) == (1, 2, 1)


def test_il_backup_non_serve_i_client(pair):
    a, b, gid = pair
    for call in (lambda: b.join_game(gid), lambda: b.get_moves_since(gid, 0)):
        assert code_of(call) == Code.NOT_PRIMARY


def test_promozione_il_backup_continua_la_partita(pair):
    a, b, gid = pair
    w = a.join_game(gid)["token"]
    bl = a.join_game(gid)["token"]
    a.make_move(gid, w, "c3-d4", 0)
    a.make_move(gid, bl, "f6-e5", 1)
    b.promote(gid, 1)                                       # il primary "muore": B prende la partita
    assert b.make_move(gid, w, "d4xf6", 2)["epoch"] == 1    # i token replicati restano validi
    assert b.make_move(gid, w, "d4xf6", 2)["seq"] == 3      # e il retry è idempotente
    assert b.get_moves_since(gid, 0)["moves"] == ["c3-d4", "f6-e5", "d4xf6"]
    b.promote(gid, 1)                                       # promozione ripetuta: nessun effetto


def test_fencing_il_vecchio_primary_non_puo_confermare(pair):
    a, b, gid = pair
    w = a.join_game(gid)["token"]
    a.join_game(gid)
    b.promote(gid, 1)                                       # A era solo lento: ora B è primary
    assert code_of(lambda: a.make_move(gid, w, "c3-d4", 0)) == Code.NOT_PRIMARY
    assert a.list_games()[0]["role"] == FENCED
    assert b.get_moves_since(gid, 0)["moves"] == []         # la mossa non è stata confermata
    assert code_of(lambda: a.get_moves_since(gid, 0)) == Code.NOT_PRIMARY  # niente letture vecchie


def test_snapshot_con_epoch_vecchio_rifiutato(pair):
    a, b, gid = pair
    b.promote(gid, 1)
    snap = {"game_id": gid, "epoch": 0, "log": [], "tokens": {}, "primary_id": 1}
    assert code_of(lambda: b.install_snapshot(snap)) == Code.STALE_EPOCH


def test_backup_irraggiungibile_il_primary_continua_senza(pair):
    a, b, gid = pair
    a.replicate = lambda peer, snap: "down"
    w = a.join_game(gid)["token"]
    a.join_game(gid)
    assert a.make_move(gid, w, "c3-d4", 0)["seq"] == 1
    assert a.list_games()[0]["peer_id"] is None             # non ritenta: vive senza backup