"""Procedural object catalogue.

Every object is defined by exact physical dimensions in cm (W x D x H) and a
list of primitive parts.  The bbox of the parts is validated against the
declared size, so the rendered mesh and the collision shape can never drift
apart (a known failure mode listed in the dataset spec, 7.10).

Swapping in a GSO/ABO GLB later only requires replacing ``parts`` by
``{"glb": path, "size": [...]}`` in the same table; every downstream consumer
(fit solver, physics, QA) only reads ``size``.
"""
from __future__ import annotations

from typing import Dict, List


def b(w: float, d: float, h: float, z0: float, dx: float = 0.0, dy: float = 0.0, mat: str = "body") -> Dict:
    return {"type": "box", "size": [w, d, h], "offset": [dx, dy, z0 + h / 2.0], "mat": mat}


def c(dia: float, h: float, z0: float, dx: float = 0.0, dy: float = 0.0, mat: str = "body") -> Dict:
    return {"type": "cyl", "d": dia, "h": h, "offset": [dx, dy, z0 + h / 2.0], "mat": mat}


CATALOG: Dict[str, Dict] = {
    # ---------------------------- scene A: kitchen ------------------------- #
    "cereal_box": {
        "label": "麦片盒", "label_en": "cereal box", "color": [0.72, 0.14, 0.10],
        "rigid": "box", "size": [19.0, 8.0, 30.0],
        "parts": [b(19, 8, 27, 0, mat="body"), b(19, 8, 3, 27, mat="accent")],
    },
    "pot": {
        "label": "汤锅", "label_en": "stock pot", "color": [0.68, 0.70, 0.72],
        "rigid": "cylinder", "size": [28.0, 25.0, 26.0],
        "parts": [
            c(24, 22, 0, mat="body"),
            c(25, 2, 22, mat="accent"),
            c(5, 2, 24, mat="dark"),
            b(2, 4, 2, 16, dx=-13, mat="dark"),
            b(2, 4, 2, 16, dx=13, mat="dark"),
        ],
    },
    "bottle": {
        "label": "玻璃瓶", "label_en": "glass bottle", "color": [0.20, 0.38, 0.22],
        "rigid": "cylinder", "size": [8.0, 8.0, 31.0],
        "parts": [
            c(8, 22, 0, mat="body"),
            c(3.2, 6, 22, mat="body"),
            c(3.6, 3, 28, mat="dark"),
        ],
    },
    "air_fryer": {
        "label": "空气炸锅", "label_en": "air fryer", "color": [0.16, 0.17, 0.19],
        "rigid": "box", "size": [32.0, 36.0, 36.0],
        "parts": [
            b(32, 36, 30, 0, mat="body"),
            b(28, 30, 6, 30, mat="accent"),
            b(6, 2, 4, 24, dy=16.5, mat="dark"),
        ],
    },
    "thermos": {
        "label": "保温壶", "label_en": "vacuum flask", "color": [0.80, 0.82, 0.85],
        "rigid": "cylinder", "size": [11.0, 11.0, 44.0],
        "parts": [c(11, 38, 0, mat="body"), c(9.6, 6, 38, mat="accent")],
    },
    "cutting_board": {
        "label": "案板", "label_en": "cutting board", "color": [0.76, 0.58, 0.34],
        "rigid": "box", "size": [74.0, 28.0, 3.0],
        "parts": [b(74, 28, 3, 0, mat="body")],
    },
    # --------------------------- scene B: warehouse ------------------------ #
    "pallet": {
        "label": "托盘", "label_en": "loaded pallet", "color": [0.55, 0.42, 0.26],
        "rigid": "box", "size": [110.0, 80.0, 30.0],
        "parts": [b(110, 80, 14, 0, mat="body"), b(100, 70, 16, 14, mat="accent")],
    },
    "crate": {
        "label": "周转箱", "label_en": "plastic crate", "color": [0.18, 0.42, 0.66],
        "rigid": "box", "size": [90.0, 55.0, 34.0],
        "parts": [b(90, 55, 26, 0, mat="body"), b(90, 55, 8, 26, mat="accent")],
    },
    "carton": {
        "label": "纸箱", "label_en": "cardboard carton", "color": [0.64, 0.48, 0.30],
        "rigid": "box", "size": [60.0, 50.0, 48.0],
        "parts": [b(60, 50, 44, 0, mat="body"), b(60, 50, 4, 44, mat="accent")],
    },
    "foam_box": {
        "label": "泡沫箱", "label_en": "foam box", "color": [0.92, 0.93, 0.94],
        "rigid": "box", "size": [70.0, 50.0, 28.0],
        "parts": [b(70, 50, 25, 0, mat="body"), b(70, 50, 3, 25, mat="accent")],
    },
    "drum": {
        "label": "圆柱桶", "label_en": "steel drum", "color": [0.22, 0.30, 0.38],
        "rigid": "cylinder", "size": [58.0, 58.0, 42.0],
        "parts": [c(58, 40, 0, mat="body"), c(56, 2, 40, mat="accent")],
    },
    "long_bin": {
        "label": "长条周转箱", "label_en": "long parts bin", "color": [0.90, 0.55, 0.12],
        "rigid": "box", "size": [105.0, 40.0, 22.0],
        "parts": [b(105, 40, 19, 0, mat="body"), b(105, 40, 3, 19, mat="accent")],
    },
}


def parts_bbox(parts: List[Dict]) -> List[float]:
    lo = [1e9, 1e9, 1e9]
    hi = [-1e9, -1e9, -1e9]
    for p in parts:
        if p["type"] == "box":
            sx, sy, sz = p["size"]
        else:
            sx, sy, sz = p["d"], p["d"], p["h"]
        cx, cy, cz = p["offset"]
        for i, (c0, s) in enumerate(zip((cx, cy, cz), (sx, sy, sz))):
            lo[i] = min(lo[i], c0 - s / 2.0)
            hi[i] = max(hi[i], c0 + s / 2.0)
    return [round(hi[0] - lo[0], 3), round(hi[1] - lo[1], 3), round(hi[2] - lo[2], 3)]


def validate_catalog() -> None:
    for oid, o in CATALOG.items():
        bb = parts_bbox(o["parts"])
        if any(abs(a - b) > 1e-6 for a, b in zip(bb, o["size"])):
            raise AssertionError(f"{oid}: parts bbox {bb} != declared size {o['size']}")
