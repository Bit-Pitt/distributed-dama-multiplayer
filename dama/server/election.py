from __future__ import annotations

import threading
from typing import Callable

from ..common.config import Timing
from ..common.rpc import Unreachable


class FloodMax:
    """Elezione del leader con FloodMax, adattata a un sistema reale.

    Algoritmo (a round): ogni nodo parte con max_uid = proprio id. Per `rounds`
    (= diametro del grafo) round manda il suo max_uid a tutti i vicini e aggiorna
    max_uid con quelli che riceve. Finiti i round, il nodo con id == max_uid è il
    leader; gli altri sanno già che il leader è max_uid: nessun annuncio.

    Adattamenti al mondo reale:
      - un round dura `round_duration` secondi (i round "sincroni" sono a tempo);
      - ogni elezione ha un `term`; chi riceve un flood per un term nuovo si unisce
        subito, quindi basta che UN nodo si accorga del guasto perché partano tutti;
      - le elezioni partono per timeout (guasto del leader) o all'avvio;
      - nessuna preemption: un nodo che rientra adotta il leader esistente (discover).
    Limite: FloodMax assume che i nodi non cadano *durante* l'elezione; se succede
    gli esiti possono divergere, ma gli heartbeat e i timeout fanno ripartire l'elezione.
    """

    def __init__(self, my_id: int, peer_ids: list[int], neighbor_ids: list[int], rounds: int,
                 call_peer: Callable[..., dict], timing: Timing,
                 on_leader_change: Callable[[int, int], None],
                 log: Callable[[str], None] = lambda m: None):
        self.my_id = my_id
        self.peer_ids = sorted(peer_ids)          # tutti gli altri nodi (discover, controllo)
        self.neighbor_ids = sorted(neighbor_ids)  # vicini nel grafo di FloodMax
        self.rounds = rounds
        self._call_peer = call_peer
        self._timing = timing
        self._on_leader_change = on_leader_change
        self._log = log
        self._lock = threading.RLock()
        self._term = 0                            # term dell'ultima elezione conclusa
        self._leader_id: int | None = None
        self._electing_term: int | None = None    # term dell'elezione in corso (se c'è)
        self._max_uid = my_id
        self._done = threading.Event()            # set = nessuna elezione in corso
        self._done.set()
        self._halt = threading.Event()

    @property
    def term(self) -> int:
        return self._term

    @property
    def leader_id(self) -> int | None:
        return self._leader_id

    def stop(self) -> None:
        self._halt.set()
        self._done.set()

    # ---------- messaggio in ingresso ----------
    def handle_flood(self, term: int, uid: int) -> dict:
        """Un vicino mi manda il suo max_uid per l'elezione `term`."""
        with self._lock:
            if self._electing_term == term:
                self._max_uid = max(self._max_uid, uid)
                return {"ok": True}
            if term <= max(self._term, self._electing_term or 0):  # elezione vecchia
                return {"ok": False, "term": self._term, "leader_id": self._leader_id}
        self._begin(term, uid)  # elezione nuova: mi unisco
        return {"ok": True}

    # ---------- elezione ----------
    def run_election(self) -> None:
        """Avvia un'elezione (se non ce n'è già una) e ne attende la fine."""
        with self._lock:
            start_term = self._term + 1 if self._electing_term is None else None
        if start_term is not None:
            self._begin(start_term, self.my_id)
        self._done.wait(self.rounds * self._timing.round_duration + 2 * self._timing.rpc_timeout)

    def _begin(self, term: int, uid: int) -> None:
        with self._lock:
            if self._electing_term == term:
                self._max_uid = max(self._max_uid, uid)
                return
            if term <= max(self._term, self._electing_term or 0):
                return
            self._electing_term = term  # un'elezione più recente soppianta quella in corso
            self._max_uid = max(self.my_id, uid)
            self._done.clear()
        self._log(f"elezione term {term}")
        threading.Thread(target=self._run_rounds, args=(term,), daemon=True).start()

    def _run_rounds(self, term: int) -> None:
        for _ in range(self.rounds):
            with self._lock:
                if self._electing_term != term:
                    return  # soppiantata o annullata
                current = self._max_uid
            self._flood(term, current)
            if self._halt.wait(self._timing.round_duration):
                return
        with self._lock:
            if self._electing_term != term:
                return
            winner = self._max_uid
            self._term, self._leader_id = term, winner
            self._electing_term = None
        self._log(f"leader = {winner} (term {term})")
        self._on_leader_change(winner, term)
        self._done.set()

    def _flood(self, term: int, uid: int) -> None:
        """Manda (in parallelo) il mio max_uid a tutti i vicini."""
        replies: list[dict] = []

        def send(pid: int) -> None:
            try:
                replies.append(self._call_peer(pid, "flood", term, uid))
            except Unreachable:
                pass

        threads = [threading.Thread(target=send, args=(pid,), daemon=True) for pid in self.neighbor_ids]
        for t in threads:
            t.start()
        for t in threads:
            t.join(2 * self._timing.rpc_timeout)
        for r in list(replies):  # qualcuno ha già concluso un'elezione uguale o più recente
            if not r["ok"] and r["leader_id"] is not None and r["term"] >= term:
                self.adopt(r["leader_id"], r["term"])

    # ---------- adozione di un leader già noto ----------
    def adopt(self, leader_id: int, term: int) -> dict:
        """Adotta (term, leader) se non è più vecchio di quello che so."""
        with self._lock:
            known = (self._term, self._leader_id if self._leader_id is not None else -1)
            if (term, leader_id) < known:
                return {"ok": False, "term": self._term, "leader_id": self._leader_id}
            changed = leader_id != self._leader_id or term != self._term
            self._term, self._leader_id = term, leader_id
            if self._electing_term is not None and term >= self._electing_term:
                self._electing_term = None  # elezione conclusa altrove
                self._done.set()
        if changed:
            self._log(f"leader = {leader_id} (term {term})")
            self._on_leader_change(leader_id, term)
        return {"ok": True, "term": term, "leader_id": leader_id}

    def discover(self) -> bool:
        """All'avvio: se un altro nodo conosce già un leader lo adotto, senza elezione."""
        best = self._best_known()
        if best is None:
            return False
        self.adopt(best[1], best[0])
        return True

    def check_superseded(self) -> None:
        """Il leader controlla che nessuno conosca un (term, leader) più recente del suo."""
        best = self._best_known()
        if best is not None and best > (self._term, self.my_id):
            self.adopt(best[1], best[0])  # mi faccio da parte

    def _best_known(self) -> tuple[int, int] | None:
        best: tuple[int, int] | None = None
        for pid in self.peer_ids:
            try:
                reply = self._call_peer(pid, "get_leader")
            except Unreachable:
                continue
            if reply["leader"] is not None:
                candidate = (reply["term"], reply["leader"]["id"])
                if best is None or candidate > best:
                    best = candidate
        return best