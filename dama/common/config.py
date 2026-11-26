from __future__ import annotations

import json
from pathlib import Path

OBJECT_ID = "worker"      # id fisso dell'oggetto Pyro: l'URI è prevedibile  {preso dal file cluster.json}
COMM_TIMEOUT = 3.0        # secondi, lato client
POLL_INTERVAL = 0.5       # secondi tra due polling
DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "cluster.json"


def load_seeds(path: Path = DEFAULT_CONFIG) -> list[tuple[str, int]]:
    data = json.loads(Path(path).read_text())
    return [(s["host"], int(s["port"])) for s in data["seeds"]]


def worker_uri(host: str, port: int) -> str:
    return f"PYRO:{OBJECT_ID}@{host}:{port}"