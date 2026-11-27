import pytest

from dama.common.config import NodeInfo, diameter, neighbors_of


def graph(edges, n):
    nb = {i: [] for i in range(1, n + 1)}
    for a, b in edges:
        nb[a].append(b)
    return [NodeInfo(i, "h", 9000 + i, tuple(nb[i])) for i in range(1, n + 1)]


def test_grafo_completo_di_default():
    nodes = [NodeInfo(i, "h", 9000 + i) for i in (1, 2, 3, 4)]
    assert diameter(nodes) == 1
    assert neighbors_of(nodes[0], nodes) == [2, 3, 4]


def test_linea_anello_stella():
    assert diameter(graph([(1, 2), (2, 3), (3, 4)], 4)) == 3          # linea
    assert diameter(graph([(1, 2), (2, 3), (3, 4), (4, 5), (5, 1)], 5)) == 2  # anello
    assert diameter(graph([(1, 2), (1, 3), (1, 4)], 4)) == 2          # stella


def test_gli_archi_sono_non_orientati():
    nodes = graph([(1, 2), (2, 3)], 3)
    assert neighbors_of(nodes[1], nodes) == [1, 3]


def test_grafo_non_connesso():
    with pytest.raises(ValueError):
        diameter(graph([(1, 2), (3, 4)], 4))