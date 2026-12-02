"""Small IO / math helpers shared by the pipeline scripts."""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Iterable, List

CM = 0.01  # 1 cm in meters (single source of truth for unit conversion)


def jdump(obj: Any, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def jload(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def jl_write(items: Iterable[Dict], path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")


def jl_read(path: str) -> List[Dict]:
    out = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def rnd(x: float, nd: int = 3) -> float:
    return float(round(float(x) + 0.0, nd))


def round_dict(d: Dict[str, float], nd: int = 3) -> Dict[str, float]:
    return {k: rnd(v, nd) for k, v in d.items()}
