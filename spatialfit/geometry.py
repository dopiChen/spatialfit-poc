"""Deterministic geometry solver.

Every answer in the dataset is produced here from sizes that are stored in
``scene.json`` / ``objects.json``.  No answer is hand written: the QA builder
*and* the independent evaluator call these functions.

Unit convention: centimetres everywhere in this module.
"""
from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

TOL_YES = 1.0      # margin >= +1 cm  -> fits
TOL_CRIT = 3.0     # |margin| < 3 cm  -> "hard" split
EPS = 1e-9

# --------------------------------------------------------------------------- #
# fit
# --------------------------------------------------------------------------- #


def fit_margins(level: Dict, size_cm: Sequence[float]) -> Dict[str, float]:
    """Margins of an axis-aligned object inside an axis-aligned bay.

    ``size_cm`` = (width_x, depth_y, height_z) of the object's tight bbox.
    The object is assumed to be inserted in its canonical upright orientation.
    """
    w, d, h = size_cm
    return {
        "height": level["clear_height_cm"] - h,
        "width": level["clear_width_cm"] - w,
        "depth": level["clear_depth_cm"] - d,
    }


def solve_fit(level: Dict, size_cm: Sequence[float]) -> Dict:
    """Three-valued fit decision with the rule from the dataset spec.

    any margin <= -1 cm      -> no
    all margins >= +1 cm     -> yes
    anything in between      -> critical / ambiguous -> hard split
    """
    m = fit_margins(level, size_cm)
    mn = min(m.values())
    if mn <= -TOL_YES:
        answer = "no"
    elif mn >= TOL_YES:
        answer = "yes"
    else:  # -1 < min < +1
        answer = "no" if mn < 0 else "yes"
        answer = "critical"

    near = [k for k, v in m.items() if abs(v) < TOL_CRIT]
    n_fail = sum(1 for v in m.values() if v <= -TOL_YES)
    if len(near) >= 2 or (len(near) == 1 and n_fail >= 2):
        hard = "multi-constraint"
    elif len(near) == 1 or n_fail >= 2:
        hard = "hard"
    else:
        hard = "easy"

    binding = min(m, key=lambda k: m[k])
    return {
        "answer": answer,
        "margins_cm": {k: round(v, 3) for k, v in m.items()},
        "binding_constraint": binding,
        "min_margin_cm": round(mn, 3),
        "hard_level": hard,
        "near_limits": near,
    }


def fit_answer(level: Dict, size_cm: Sequence[float]) -> str:
    """Collapse the critical case to a yes/no answer (critical -> fails the
    strict +1 cm rule, i.e. treated as 'no' for scoring but flagged)."""
    r = solve_fit(level, size_cm)
    if r["answer"] in ("yes", "no"):
        return r["answer"]
    return "yes" if min(r["margins_cm"].values()) > 0 else "no"


def strict_rule_answer(level: Dict, size_cm: Sequence[float]) -> str:
    """Literal transcription of the spec rule (used by the evaluator)."""
    m = fit_margins(level, size_cm)
    if any(v <= -TOL_YES for v in m.values()):
        return "no"
    if all(v >= TOL_YES for v in m.values()):
        return "yes"
    # -1 < margin < 1 for the binding constraint -> critical bucket
    return "critical"


# --------------------------------------------------------------------------- #
# measure
# --------------------------------------------------------------------------- #


def solve_measure(level: Dict, size_cm: Sequence[float], kind: str) -> Dict:
    """kind in {height, width, depth}.  Returns signed clearance-object diff."""
    w, d, h = size_cm
    if kind == "height":
        clearance, obj = level["clear_height_cm"], h
    elif kind == "width":
        clearance, obj = level["clear_width_cm"], w
    elif kind == "depth":
        clearance, obj = level["clear_depth_cm"], d
    else:
        raise ValueError(kind)
    diff = clearance - obj
    if abs(diff) < 1e-9:
        rel, text = "same", "一样"
    elif diff > 0:
        rel, text = "greater", f"多 {abs(diff):.0f} 厘米"
    else:
        rel, text = "less", f"少 {abs(diff):.0f} 厘米"
    return {
        "kind": kind,
        "clearance_cm": clearance,
        "object_cm": obj,
        "diff_cm": round(diff, 3),
        "relation": rel,
        "text": text,
    }


# --------------------------------------------------------------------------- #
# rectangle helpers (all rects are (xmin, xmax, ymin, ymax) in cm, 2-D)
# --------------------------------------------------------------------------- #


def rect_from_center(cx: float, cy: float, w: float, d: float) -> Tuple[float, float, float, float]:
    return (cx - w / 2.0, cx + w / 2.0, cy - d / 2.0, cy + d / 2.0)


def rect_intersection(a, b):
    x0, x1 = max(a[0], b[0]), min(a[1], b[1])
    y0, y1 = max(a[2], b[2]), min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, x1, y0, y1)


def rect_area(a) -> float:
    return max(0.0, a[1] - a[0]) * max(0.0, a[3] - a[2])


def _segment_hits_rect(p0, p1, rect, pad: float = 0.0) -> bool:
    """Liang-Barsky segment/rect intersection (2-D)."""
    x0, x1, y0, y1 = rect[0] - pad, rect[1] + pad, rect[2] - pad, rect[3] + pad
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, p0[0] - x0), (dx, x1 - p0[0]), (-dy, p0[1] - y0), (dy, y1 - p0[1])):
        if abs(p) < EPS:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                if t > t1:
                    return False
                t0 = max(t0, t)
            else:
                if t < t0:
                    return False
                t1 = min(t1, t)
    return True


def door_max_open_angle(hinge_xy, radius_cm: float, rect, sign: int = +1,
                        step_deg: float = 0.5, max_deg: float = 90.0) -> Dict:
    """Largest door opening angle before the panel sweep hits ``rect``.

    sign=+1 : door closed along +x from the hinge, opens towards +y
    sign=-1 : door closed along -x from the hinge, opens towards +y
    """
    hx, hy = hinge_xy
    blocked_from = None
    ang = 0.0
    while ang <= max_deg + EPS:
        a = math.radians(ang)
        p1 = (hx + sign * radius_cm * math.cos(a), hy + radius_cm * math.sin(a))
        if _segment_hits_rect((hx, hy), p1, rect, pad=1.0):
            blocked_from = ang
            break
        ang += step_deg
    free = max_deg if blocked_from is None else max(0.0, blocked_from - step_deg)
    return {
        "max_open_deg": round(free, 1),
        "blocked_from_deg": None if blocked_from is None else round(blocked_from, 1),
        "fully_open": blocked_from is None,
        "radius_cm": radius_cm,
    }


def outlet_coverage(outlet_rect, object_rect, wall_tolerance_cm: float = 6.0) -> Dict:
    """Fraction of a wall outlet covered by an appliance standing in front of it."""
    inter = rect_intersection(outlet_rect, object_rect)
    area = rect_area(outlet_rect)
    cov = rect_area(inter) / area if (inter and area > 0) else 0.0
    return {"coverage": round(cov, 3), "covered": cov >= 0.5}


def stability(level_rect, object_rect, com_xy) -> Dict:
    """Tipping check: CoM must project inside object∩support.

    Returns margin to the closest support edge; negative -> tips over.
    """
    support = rect_intersection(level_rect, object_rect)
    if support is None:
        return {"stable": False, "margin_cm": -999.0, "support": None}
    x0, x1, y0, y1 = support
    cx, cy = com_xy
    inside = (x0 < cx < x1) and (y0 < cy < y1)
    margin = min(cx - x0, x1 - cx, cy - y0, y1 - cy) if inside else -1.0
    return {
        "stable": inside,
        "margin_cm": round(margin, 2),
        "support_rect": [round(v, 2) for v in support],
        "com_xy": [round(cx, 2), round(cy, 2)],
    }


def top_access(level_clear_height_cm: float, object_height_cm: float, need_cm: float = 10.0) -> Dict:
    spare = level_clear_height_cm - object_height_cm
    return {
        "spare_cm": round(spare, 2),
        "need_cm": need_cm,
        "accessible": spare + EPS >= need_cm,
    }


def fork_entry(deck_bottom_cm: float, fork_thickness_cm: float = 10.0) -> Dict:
    return {
        "gap_cm": round(deck_bottom_cm, 2),
        "need_cm": fork_thickness_cm,
        "entry_ok": deck_bottom_cm + EPS >= fork_thickness_cm,
    }
