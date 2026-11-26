"""Debug interattivo dell'engine.

Uso:  python -m dama.engine [mossa ...]
      (le mosse passate come argomenti vengono giocate subito)
"""
from __future__ import annotations

import sys

from . import (
    Color, IllegalMoveError, apply_move, legal_moves, move_from_str,
    move_to_str, replay, resign, resign_to_str, winner,
)

HELP = """comandi:
  <mossa>        es. c3-d4  oppure  c3xe5xg7
  moves          elenca le mosse legali
  log            mostra il log delle mosse
  undo           annulla l'ultima voce del log
  resign [w|b]   resa (default: il giocatore di turno)
  help, quit"""


def main(argv: list[str]) -> None:
    log = list(argv)
    try:
        state = replay(log)
    except IllegalMoveError as exc:
        print(f"log iniziale non valido: {exc}")
        return
    print("o/O = bianco (pedina/re), x/X = nero.  'help' per i comandi.")
    while True:
        print("\n" + str(state))
        win = winner(state)
        if win is not None:
            print(f"*** Partita finita: vince {win.name} ***")
        try:
            cmd = input(f"[{len(log)}] {state.turn.name} > ").strip().lower()
        except EOFError:
            break
        if not cmd:
            continue
        parts = cmd.split()
        try:
            if cmd in ("q", "quit", "exit"):
                break
            elif cmd == "help":
                print(HELP)
            elif cmd == "moves":
                print(", ".join(sorted(move_to_str(m) for m in legal_moves(state))) or "(nessuna)")
            elif cmd == "log":
                print(" ".join(log) or "(vuoto)")
            elif cmd == "undo":
                if log:
                    log.pop()
                    state = replay(log)
            elif parts[0] == "resign":
                color = Color(parts[1]) if len(parts) > 1 else state.turn
                state = resign(state, color)
                log.append(resign_to_str(color))
            else:
                move = move_from_str(state, cmd)
                state = apply_move(state, move)
                log.append(move_to_str(move))
        except (IllegalMoveError, ValueError) as exc:
            print(f"errore: {exc}")


if __name__ == "__main__":
    main(sys.argv[1:])