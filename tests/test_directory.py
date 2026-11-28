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


def game(gid, role="primary", epoch=0, peer=None, over=False):
    return {"game_id": gid, "players": 2, "moves": 5, "over": over,
            "role": role, "epoch": epoch, "peer_id": peer}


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


def entry(d, gid):
    return next(g for g in d.list_games() if g["game_id"] == gid)


# ---------- assegnazione ----------
def test_nessun_worker_prima_del_primo_report(clock):
    assert code_of(Directory(2.0, clock).pick_worker) == Code.NO_WORKER


def test_least_connections_a_parita_vince_id_basso(d):
    assert d.pick_worker() == N1


def test_least_connections_distribuisce(d):
    picks = []
    for i in range(6):
        w = d.pick_worker()
        d.add_game(f"g{i}", w.id, None)
        picks.append(w.id)
    assert sorted(picks) == [1, 1, 2, 2, 3, 3]


def test_il_backup_e_un_altro_nodo_meno_carico(d):
    d.add_game("a", 1, 2)
    assert d.pick_backup(1) == N2          # 2 e 3 hanno carico 0: a parità vince l'id più basso
    d.add_game("b", 2, None)
    assert d.pick_backup(1) == N3          # ora 2 ha un primary, 3 no
    assert d.pick_backup(2) == N3          # mai il primary stesso


def test_nessun_backup_se_e_l_unico_nodo_vivo(clock):
    d = Directory(2.0, clock)
    d.report(N1, "b1", [])
    assert d.pick_backup(1) is None


def test_le_partite_finite_non_contano_nel_carico(d):
    d.report(N1, "boot1", [game("a", over=True), game("b", over=True)])
    d.report(N2, "boot2", [game("c")])
    d.report(N3, "boot3", [game("e")])
    assert d.pick_worker() == N1


# ---------- failover ----------
def test_se_il_primary_muore_il_backup_viene_promosso(d):
    d.add_game("g", 1, 2)
    assert d.failover(1) == [("g", 2, 1)]
    e = entry(d, "g")
    assert (e["primary"], e["backup"], e["epoch"]) == (2, None, 1)  # niente nuovo backup
    assert d.locate("g") == N2


def test_senza_backup_vivo_nessuna_promozione(d, clock):
    d.add_game("g", 1, 2)
    d.mark_down(2)  # il backup è già giù
    d.mark_down(1)  # e ora cade anche il primary
    assert d.failover(1) == []
    assert code_of(d.locate, "g") == Code.NODE_DOWN


def test_se_muore_il_backup_il_primary_resta_primary(d):
    d.add_game("g", 1, 2)
    assert d.failover(2) == []
    assert d.locate("g") == N1


def test_sweep_poi_failover(d, clock):
    d.add_game("g", 1, 2)
    clock.t = 1.0
    d.report(N2, "boot2", [])
    d.report(N3, "boot3", [])
    clock.t = 3.5  # N1 muto da 3.5s; N2 e N3 da 2.5s
    d.report(N2, "boot2", [])
    d.report(N3, "boot3", [])
    assert d.sweep() == [1]
    assert d.failover(1) == [("g", 2, 1)]


def test_un_primary_con_epoch_vecchio_viene_ignorato(d):
    d.add_game("g", 1, 2)
    d.failover(1)                                   # ora primary = 2, epoch 1
    d.report(N1, "boot1", [game("g", epoch=0, peer=2)])   # il vecchio primary (lento) si rifà vivo
    assert entry(d, "g")["primary"] == 2
    d.report(N2, "boot2", [game("g", epoch=1, peer=None)])
    assert entry(d, "g")["epoch"] == 1


def test_un_worker_lento_che_torna_rivive(d, clock):
    d.add_game("g", 1, None)
    clock.t = 5.0
    d.sweep()
    assert code_of(d.locate, "g") == Code.NODE_DOWN
    d.report(N1, "boot1", [game("g")])
    assert d.locate("g") == N1


# ---------- riavvio di un nodo ----------
def test_riavvio_del_primary_con_backup_vivo_promuove_il_backup(d):
    d.add_game("g", 1, 2)
    assert d.report(N1, "boot1-nuovo", []) == [("g", 2, 1)]
    assert d.locate("g") == N2


def test_riavvio_del_primary_senza_backup_perde_la_partita(d):
    d.add_game("g", 1, None)
    assert d.report(N1, "boot1-nuovo", []) == []
    assert code_of(d.locate, "g") == Code.NO_SUCH_GAME


# ---------- ricostruzione dai report (nuovo leader) ----------
def test_ricostruzione_dai_report_primary_e_backup(clock):
    d = Directory(2.0, clock)
    d.report(N2, "b2", [game("g", role="backup", peer=1)])   # arriva prima il backup
    d.report(N1, "b1", [game("g", role="primary", peer=2)])  # poi il primary: prevale
    e = entry(d, "g")
    assert (e["primary"], e["backup"], e["epoch"]) == (1, 2, 0)
    assert d.locate("g") == N1


def test_locate_e_list(d):
    d.add_game("g", 2, 3)
    assert d.locate("g") == N2
    assert code_of(d.locate, "zzz") == Code.NO_SUCH_GAME
    assert d.list_games() == [{"game_id": "g", "primary": 2, "backup": 3, "epoch": 0,
                               "players": 0, "moves": 0, "over": False, "alive": True}]