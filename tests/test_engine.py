import pytest

from dama.engine import (
    Color, GameState, IllegalMoveError, Move, Piece,
    apply_move, legal_moves, move_from_str, move_to_str, replay, winner, resign
)
from dama.engine.notation import str_to_square as sq


def state_from(pieces: dict[str, Piece], turn: Color) -> GameState:
    return GameState({sq(k): v for k, v in pieces.items()}, turn)


def moves_str(state: GameState) -> set[str]:
    return {move_to_str(m) for m in legal_moves(state)}


W, B = Color.WHITE, Color.BLACK


def perft(state: GameState, depth: int) -> int:
    if depth == 0:
        return 1
    return sum(perft(apply_move(state, m), depth - 1) for m in legal_moves(state))


@pytest.mark.parametrize("depth, nodes", [(1, 7), (2, 49), (3, 302), (4, 1469), (5, 7361)])
def test_perft_posizione_iniziale(depth, nodes):
    # valori di riferimento noti per la dama americana
    assert perft(GameState.initial(), depth) == nodes


def test_posizione_iniziale():
    s = GameState.initial()
    assert len(s.pieces) == 24 and s.turn is W
    assert moves_str(s) == {"a3-b4", "c3-b4", "c3-d4", "e3-d4", "e3-f4", "g3-f4", "g3-h4"}


def test_presa_obbligatoria():
    s = state_from({"c3": Piece(W), "d4": Piece(B), "a1": Piece(W)}, W)
    assert moves_str(s) == {"c3xe5"}


def test_salto_multiplo():
    s = state_from({"a1": Piece(W), "b2": Piece(B), "d4": Piece(B)}, W)
    assert moves_str(s) == {"a1xc3xe5"}
    after = apply_move(s, move_from_str(s, "a1xc3xe5"))
    assert set(after.pieces) == {sq("e5")} and after.turn is B


def test_promozione_termina_la_mossa():
    # arrivando in ultima riga con una pedina la mossa finisce, anche se potrebbe continuare da re
    s = state_from({"e5": Piece(W), "f6": Piece(B), "f8": Piece(B)}, W)
    assert moves_str(s) == {"e5xg7"}
    s = state_from({"f6": Piece(W), "g7": Piece(B), "e7": Piece(B)}, W)
    assert moves_str(s) == {"f6xh8", "f6xd8"}
    after = apply_move(s, move_from_str(s, "f6xh8"))
    assert after.pieces[sq("h8")].king


def test_la_pedina_non_cattura_all_indietro_il_re_si():
    man = state_from({"d4": Piece(W), "c3": Piece(B)}, W)
    assert moves_str(man) == {"d4-c5", "d4-e5"}
    king = state_from({"d4": Piece(W, True), "c3": Piece(B)}, W)
    assert moves_str(king) == {"d4xb2"}


def test_non_si_salta_due_volte_la_stessa_pedina():
    s = state_from({"a1": Piece(W, True), "b2": Piece(B), "b4": Piece(B), "d2": Piece(B), "d4": Piece(B)}, W)
    for m in legal_moves(s):
        assert len(set(m.captured)) == len(m.captured)


def test_mossa_illegale():
    s = GameState.initial()
    with pytest.raises(IllegalMoveError):
        move_from_str(s, "a3-a4")
    with pytest.raises(IllegalMoveError):
        apply_move(s, Move((sq("a3"), sq("c5"))))


def test_vittoria_e_replay():
    s = state_from({"a1": Piece(W)}, B)
    assert winner(s) is W
    assert winner(GameState.initial()) is None
    log = ["c3-d4", "f6-e5", "d4xf6"]
    assert replay(log[:2]).turn is W
    with pytest.raises(IllegalMoveError):
        replay(["c3-d4", "f6-e5", "a3-b4"])  # presa obbligatoria ignorata


def test_resa():
    s = GameState.initial()
    s2 = resign(s, B)  # il nero può arrendersi anche se non è il suo turno
    assert winner(s2) is W and legal_moves(s2) == []
    with pytest.raises(IllegalMoveError):
        apply_move(s2, Move((sq("c3"), sq("d4"))))
    with pytest.raises(IllegalMoveError):
        resign(s2, W)  # partita già conclusa
    assert winner(replay(["c3-d4", "resign:w"])) is B
    with pytest.raises(IllegalMoveError):
        replay(["resign:w", "c3-d4"])  # nessuna mossa dopo la resa