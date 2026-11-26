from __future__ import annotations

import time

from ..common.config import POLL_INTERVAL
from ..engine import winner
from .connection import Connection
from .replica import Replica

# Lo spettatore semplicemente sincronizza la sua replica
def watch(conn: Connection, game_id: str) -> None:
    rep = Replica(conn, game_id)
    rep.sync()
    print(f"\nSpettatore della partita {game_id}  (Ctrl+C per uscire)")
    print("\n" + str(rep.state))
    while winner(rep.state) is None:
        time.sleep(POLL_INTERVAL)
        new = rep.sync()
        if new:
            print(f"\nmosse: {' '.join(new)}")
            print(str(rep.state))
    print(f"*** Partita finita: vince {winner(rep.state).name} ***")