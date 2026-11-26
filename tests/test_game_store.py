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
    assert store.list_games() == [{"game_id": gid, "players": 2, "moves": 0, "over": False}]