from __future__ import annotations

import threading
import traceback


class Monitor(threading.Thread):
    """Thread di fondo di ogni nodo: failure detection ed elezione.

    Ad ogni tick:
      - nessun leader noto  -> prova ad adottarne uno, altrimenti elezione
      - sono il leader      -> aggiorna la vista, dichiara morti i worker muti
      - sono un worker      -> heartbeat al leader; se tace troppo a lungo, elezione
    """

    def __init__(self, node):
        super().__init__(daemon=True, name=f"monitor-{node.me.id}")
        self.node = node
        self._halt = threading.Event()
        self.errors: list[str] = []  # eccezioni inattese (i test le controllano)

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        node = self.node
        while not self._halt.is_set():
            try:
                if node.election.leader_id is None:
                    if not node.election.discover():
                        node.election.run_election()
                elif node.is_leader:
                    node.leader_tick()
                else:
                    node.worker_tick()
            except Exception:  # il monitor non deve morire mai
                self.errors.append(traceback.format_exc())
                traceback.print_exc()
            self._halt.wait(node.timing.heartbeat_interval)