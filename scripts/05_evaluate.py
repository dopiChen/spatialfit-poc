#!/usr/bin/env python
"""Step 5: independent evaluator / self-check for the SpatialFit POC.

This script deliberately *does not trust* the stored ``answer`` or
``evidence`` blocks.  For every question it re-derives the answer from the raw
physical dimensions in ``scene.json`` / ``objects.json`` plus the question
``params`` and then compares against the shipped record.  It also validates:

* the 15-per-scene / 8-4-3 / 16-8-6 counts and the Fit positive/negative/
  critical split,
* that scene geometry matches the brief (kitchen 28/34/40 cm; rack 32/45 cm,
  100 cm opening width),
* that every Fit question uses the exact template
  ``{object}能放进{container}的第{level}层吗？``,
* that every declared RGB / depth / segmentation / camera artefact exists and
  has the expected shape,
* that the PyBullet cross-check reports are fully consistent.

Exit code is non-zero if any check fails.

Run:
    /disk/chenlt/envs/spatialfit/bin/python scripts/05_evaluate.py
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from spatialfit import geometry as G

OUT = os.path.join(ROOT, "out")
SCENES = ("kitchen_001", "warehouse_001")
FIT_TEMPLATE = "{object}能放进{container}的第{level}层吗？"

# What the user asked for (source of truth for the brief).
BRIEF = {
    "kitchen_001": {"net_heights": [28.0, 34.0, 40.0], "n_levels": 3, "opening_width": None},
    "warehouse_001": {"net_heights": [32.0, 45.0], "n_levels": 2, "opening_width": 100.0},
}

_checks = 0
_errors: list[str] = []


def check(cond: bool, msg: str) -> None:
    global _checks
    _checks += 1
    if not cond:
        _errors.append(msg)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def level_of(scene, idx):
    for lv in scene["container"]["levels"]:
        if lv["index"] == idx:
            return lv
    raise KeyError(f"level {idx} missing in {scene['scene_id']}")


def recompute(scene, objects, rec):
    """Return (independent_answer, scratch) computed only from raw data."""
    t, p = rec["type"], rec["params"]
    o = objects[p["object"]]
    w, d, h = o["size_cm"]

    if t == "fit":
        lv = level_of(scene, p["level"])
        m = {
            "height": lv["clear_height_cm"] - h,
            "width": lv["clear_width_cm"] - w,
            "depth": lv["clear_depth_cm"] - d,
        }
        if any(v <= -1.0 for v in m.values()):
            ans = "no"
        elif all(v >= 1.0 for v in m.values()):
            ans = "yes"
        else:  # -1 < binding margin < +1 : critical band, collapse by sign
            ans = "no" if min(m.values()) < 0 else "yes"
        return ans, {"margins": m, "critical_band": -1.0 < min(m.values()) < 1.0}

    if t == "measure":
        lv = level_of(scene, p["level"])
        kind = p["kind"]
        clear = {"height": lv["clear_height_cm"], "width": lv["clear_width_cm"],
                 "depth": lv["clear_depth_cm"]}[kind]
        obj = {"height": h, "width": w, "depth": d}[kind]
        diff = clear - obj
        return str(int(round(abs(diff)))), {"diff": diff, "clear": clear, "obj": obj}

    kind = p["kind"]
    c = scene["container"]
    if kind == "door_swing":
        door = next(dd for dd in c["doors"] if dd["name"] == p["door"])
        rect = G.rect_from_center(p["pose_xy"][0], p["pose_xy"][1], w, d)
        r = G.door_max_open_angle(door["hinge_xy"], door["width_cm"], rect, sign=door["sign"])
        return ("yes" if r["max_open_deg"] >= 89.5 else "no"), {"max_open": r["max_open_deg"]}

    if kind == "outlet_coverage":
        outlet = c["outlet"]
        counter_z = max(pp["max"][2] for pp in c["panels"] if pp["name"] == "counter_top")
        ox0, ox1 = outlet["x_range_cm"]
        oz0, oz1 = outlet["z_range_cm"]
        cx, cy = p["pose_xy"]
        obj_rect = (cx - w / 2, cx + w / 2, counter_z, counter_z + h)
        near = (cy - d / 2) <= 6.0
        cov = G.outlet_coverage((ox0, ox1, oz0, oz1), obj_rect) if near else {"coverage": 0.0, "covered": False}
        return ("yes" if cov["covered"] else "no"), {"coverage": cov["coverage"]}

    if kind == "stability":
        lv = level_of(scene, p["level"])
        x0, x1, y0, y1 = lv["footprint_cm"]
        front = y1 + p["overhang_cm"]
        obj_rect = (0 - w / 2, 0 + w / 2, front - d, front)
        com = (0.0, front - d / 2)
        r = G.stability((x0, x1, y0, y1), obj_rect, com)
        return ("yes" if not r["stable"] else "no"), {"margin": r["margin_cm"]}

    if kind == "top_access":
        lv = level_of(scene, p["level"])
        need = p.get("need_cm", 10.0)
        r = G.top_access(lv["clear_height_cm"], h, need)
        return ("yes" if r["accessible"] else "no"), {"spare": r["spare_cm"]}

    if kind == "fork_entry":
        gap = c.get("fork_gap_cm")
        need = p.get("fork_thickness_cm", 10.0)
        r = G.fork_entry(gap, need)
        return ("yes" if r["entry_ok"] else "no"), {"spare": round(r["gap_cm"] - r["need_cm"], 2)}

    raise ValueError(f"unknown consequence kind {kind}")


def check_evidence(rec, scratch):
    """Cross-check the stored evidence numbers against the recompute."""
    t, ev = rec["type"], rec["evidence"]
    tag = rec["qid"]
    if t == "fit":
        got = {c["name"]: c["margin_cm"] for c in ev["constraints"]}
        for name, val in scratch["margins"].items():
            check(abs(got.get(name, 1e9) - round(val, 3)) <= 1e-6,
                  f"{tag}: fit evidence margin[{name}] {got.get(name)} != {val:.3f}")
        check(abs(ev["min_margin_cm"] - round(min(scratch["margins"].values()), 3)) <= 1e-6,
              f"{tag}: min_margin mismatch")
    elif t == "measure":
        check(abs(ev["diff_cm"] - round(scratch["diff"], 3)) <= 1e-6,
              f"{tag}: measure evidence diff {ev['diff_cm']} != {scratch['diff']:.3f}")
    else:
        k = rec["params"]["kind"]
        if k == "door_swing":
            check(abs(ev["max_open_deg"] - scratch["max_open"]) <= 1e-6, f"{tag}: door max_open mismatch")
        elif k == "outlet_coverage":
            check(abs(ev["coverage"] - scratch["coverage"]) <= 1e-6, f"{tag}: outlet coverage mismatch")
        elif k == "stability":
            check(abs(ev["com_margin_cm"] - scratch["margin"]) <= 1e-6, f"{tag}: stability margin mismatch")
        elif k == "top_access":
            check(abs(ev["spare_cm"] - scratch["spare"]) <= 1e-6, f"{tag}: top_access spare mismatch")
        elif k == "fork_entry":
            check(abs(ev["spare_cm"] - scratch["spare"]) <= 1e-6, f"{tag}: fork spare mismatch")


def check_render(sid, scene):
    d = os.path.join(OUT, sid, "render")
    n = len(scene["cameras"])
    check(n == 3, f"{sid}: expected 3 cameras, found {n}")
    for i in range(3):
        rgb = os.path.join(d, f"rgb_{i:04d}.png")
        depth_exr = os.path.join(d, f"depth_{i:04d}.exr")
        depth_npy = os.path.join(d, f"depth_{i:04d}.npy")
        seg = os.path.join(d, f"seg_{i:04d}.png")
        cam = os.path.join(d, f"cam_{i}.json")
        for path in (rgb, depth_exr, depth_npy, seg, cam):
            check(os.path.exists(path) and os.path.getsize(path) > 256, f"{sid}: missing/empty {path}")
        if os.path.exists(rgb):
            im = Image.open(rgb)
            check(im.size == (1280, 960), f"{sid}: rgb_{i:04d}.png size {im.size} != (1280,960)")
        if os.path.exists(depth_npy):
            dep = np.load(depth_npy)
            check(dep.shape == (960, 1280), f"{sid}: depth_{i:04d}.npy shape {dep.shape} != (960,1280)")
            finite = np.isfinite(dep)
            check(finite.mean() > 0.5 and (dep[finite] > 0).mean() > 0.5,
                  f"{sid}: depth_{i:04d} has too few positive finite pixels")
        if os.path.exists(seg):
            sm = np.asarray(Image.open(seg))
            check(sm.ndim == 3 and sm.shape[2] == 3, f"{sid}: seg_{i:04d} not RGB")
        if os.path.exists(cam):
            cm = load_json(cam)
            check(len(cm.get("K", [])) == 3 and len(cm["K"][0]) == 3, f"{sid}: cam_{i} K not 3x3")
            check(np.array(cm.get("cam2world", [])).shape == (4, 4), f"{sid}: cam_{i} cam2world not 4x4")


def main():
    print("=" * 78)
    print("SpatialFit independent evaluation")
    print("=" * 78)

    all_recs = load_jsonl(os.path.join(OUT, "qa_all.jsonl"))
    check(len(all_recs) == 30, f"qa_all total {len(all_recs)} != 30")
    tcount = Counter(r["type"] for r in all_recs)
    check(tcount["fit"] == 16 and tcount["measure"] == 8 and tcount["consequence"] == 6,
          f"global type counts wrong: {dict(tcount)}")
    scount = Counter(r["scene_id"] for r in all_recs)
    check(all(scount[s] == 15 for s in SCENES), f"per-scene totals wrong: {dict(scount)}")

    fit_all = [r for r in all_recs if r["type"] == "fit"]
    bcount = Counter(r.get("bucket") for r in fit_all)
    check(bcount["positive"] == 6 and bcount["negative"] == 6 and bcount["critical"] == 4,
          f"global fit buckets wrong: {dict(bcount)}")

    # catalog integrity (declared size == primitive bbox)
    try:
        from spatialfit.catalog import CATALOG, validate_catalog
        validate_catalog()
        catalog_ok = True
    except Exception as exc:  # noqa: BLE001
        catalog_ok = False
        _errors.append(f"catalog validation failed: {exc}")
    check(catalog_ok, "catalog validate_catalog() failed")

    for sid in SCENES:
        print(f"\n--- {sid} ---")
        scene = load_json(os.path.join(OUT, sid, "scene.json"))
        objects = {o["obj_id"]: o for o in load_json(os.path.join(OUT, sid, "objects.json"))}
        recs = load_jsonl(os.path.join(OUT, sid, "qa.jsonl"))

        # ---- brief geometry ----
        brief = BRIEF[sid]
        heights = [lv["clear_height_cm"] for lv in scene["container"]["levels"]]
        check(heights == brief["net_heights"],
              f"{sid}: clear heights {heights} != brief {brief['net_heights']}")
        check(len(scene["container"]["levels"]) == brief["n_levels"],
              f"{sid}: n_levels {len(scene['container']['levels'])} != {brief['n_levels']}")
        if brief["opening_width"] is not None:
            ow = scene["container"]["opening_width_cm"]
            check(abs(ow - brief["opening_width"]) < 1e-9,
                  f"{sid}: opening width {ow} != {brief['opening_width']}")
            for lv in scene["container"]["levels"]:
                check(abs(lv["clear_width_cm"] - brief["opening_width"]) < 1e-9,
                      f"{sid}: level {lv['index']} clear width {lv['clear_width_cm']} != {brief['opening_width']}")
        print(f"  clear heights : {heights}")
        print(f"  opening width : {scene['container']['opening_width_cm']}")
        print(f"  n questions   : {len(recs)}  {dict(Counter(r['type'] for r in recs))}")

        # ---- counts ----
        rc = Counter(r["type"] for r in recs)
        check(len(recs) == 15 and rc["fit"] == 8 and rc["measure"] == 4 and rc["consequence"] == 3,
              f"{sid}: per-scene counts wrong {dict(rc)}")
        fb = Counter(r.get("bucket") for r in recs if r["type"] == "fit")
        check(fb["positive"] == 3 and fb["negative"] == 3 and fb["critical"] == 2,
              f"{sid}: fit buckets wrong {dict(fb)}")

        # ---- independent recompute of every answer ----
        mism = 0
        crit = 0
        for rec in recs:
            ans, scratch = recompute(scene, objects, rec)
            if scratch.get("critical_band"):
                crit += 1
            ok = (str(rec["answer"]) == str(ans))
            if not ok:
                mism += 1
                _errors.append(f"{rec['qid']}: stored answer {rec['answer']!r} != recomputed {ans!r}")
            check(ok, f"{rec['qid']}: answer mismatch")
            check_evidence(rec, scratch)

            # exact Fit template
            if rec["type"] == "fit":
                q = FIT_TEMPLATE.format(object=objects[rec["params"]["object"]]["label"],
                                        container=scene["container"]["label"],
                                        level=rec["params"]["level"])
                check(rec["question"] == q,
                      f"{rec['qid']}: question {rec['question']!r} != template {q!r}")

            # declared artefacts exist
            for im in rec.get("images", []):
                check(os.path.exists(os.path.join(OUT, sid, im)), f"{rec['qid']}: missing image {im}")
            for cp in rec.get("camera_params", []):
                check(os.path.exists(os.path.join(OUT, sid, cp)), f"{rec['qid']}: missing cam {cp}")

        # ---- render artefacts ----
        check_render(sid, scene)

        # ---- physics cross-check ----
        rep = load_json(os.path.join(OUT, sid, "collision_report.json"))
        s = rep["summary"]
        check(s["fit_total"] == 8 and s["fit_consistent"] == 8,
              f"{sid}: physics fit {s['fit_consistent']}/{s['fit_total']} != 8/8")
        check(s["consequence_total"] >= 1 and s["consequence_consistent"] == s["consequence_total"],
              f"{sid}: physics consequence mismatch {s}")
        check(all(c["consistent"] for c in rep["fit_cases"]), f"{sid}: some fit case inconsistent")

        print(f"  answer recompute: {len(recs)-mism}/{len(recs)} match  (critical-band cases: {crit})")
        print(f"  physics         : fit {s['fit_consistent']}/{s['fit_total']}, "
              f"consequence {s['consequence_consistent']}/{s['consequence_total']}")
        print(f"  renders         : 3 views (rgb/exr/seg/npy) OK")

    print("\n" + "=" * 78)
    print(f"checks run : {_checks}")
    if _errors:
        print(f"RESULT     : FAIL  ({len(_errors)} problems)")
        for e in _errors[:40]:
            print("  -", e)
        sys.exit(1)
    print("RESULT     : PASS  (all checks green)")
    print("=" * 78)


if __name__ == "__main__":
    main()
