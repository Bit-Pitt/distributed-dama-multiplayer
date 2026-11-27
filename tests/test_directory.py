import pytest

from dama.common.config import NodeInfo
from dama.common.errors import Code, GameError
from dama.server.leader import Directory

N1, N2, N3 = (NodeInfo(i, "127.0.0.1", 9000 + i) for i in (1, 2, 3))


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def game(gid, over=False):
    return {"game_id": gid, "players": 2, "moves": 5, "over": over}


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def d(clock):
    d = Directory(worker_timeout=2.0, clock=clock)
    for n in (N1, N2, N3):
        d.report(n, f"boot{n.id}", [])
    return d


def code_of(fn, *args):
    with pytest.raises(GameError) as info:
        fn(*args)
    return info.value.code


def test_nessun_worker_prima_del_primo_report(clock):
    assert code_of(Directory(2.0, clock).pick_worker) == Code.NO_WORKER


def test_least_connections_a_parita_vince_id_basso(d):
    assert d.pick_worker() == N1


def test_least_connections_distribuisce(d):
    picks = []
    for i in range(6):
        w = d.pick_worker()
        d.add_game(f"g{i}", w.id)
        picks.append(w.id)
    assert sorted(picks) == [1, 1, 2, 2, 3, 3]


def test_le_partite_finite_non_contano_nel_carico(d):
    d.report(N1, "boot1", [game("a", over=True), game("b", over=True)])
    d.report(N2, "boot2", [game("c")])
    d.report(N3, "boot3", [game("e")])
    assert d.pick_worker() == N1


def test_worker_muto_e_dichiarato_morto_ed_escluso(d, clock):
    d.add_game("g", N1.id)
    clock.t = 1.0
    d.report(N2, "boot2", [])
    d.report(N3, "boot3", [])
    clock.t = 3.5  # N1 muto da 3.5s (> 2.0); N2 e N3 da 2.5s: anche loro oltre la soglia
    d.report(N3, "boot3", [])
    assert set(d.sweep()) == {1, 2}
    assert d.pick_worker() == N3
    assert code_of(d.locate, "g") == Code.NODE_DOWN


def test_un_worker_lento_che_torna_rivive(d, clock):
    d.add_game("g", N1.id)
    clock.t = 5.0
    d.sweep()
    assert code_of(d.locate, "g") == Code.NODE_DOWN
    d.report(N1, "boot1", [game("g")])
    assert d.locate("g") == N1


def test_riavvio_di_un_nodo_dimentica_le_sue_partite(d):
    d.report(N1, "boot1", [game("g")])
    assert d.locate("g") == N1
    d.report(N1, "boot1-nuovo", [])  # stesso id, altro boot_id: stato perso
    assert code_of(d.locate, "g") == Code.NO_SUCH_GAME


def test_locate_e_list(d):
    d.add_game("g", N2.id)
    assert d.locate("g") == N2
    assert code_of(d.locate, "zzz") == Code.NO_SUCH_GAME
    assert d.list_games() == [
        {"game_id": "g", "node_id": 2, "players": 0, "moves": 0, "over": False, "alive": True}
    ]