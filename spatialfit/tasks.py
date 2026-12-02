"""Template-based QA generation.

The *question text* comes from templates; the *answer* always comes from
``geometry.py`` evaluated on the dimensions stored in scene.json/objects.json.
``params`` is kept in every record so the evaluator can rebuild the answer
without looking at the evidence block.
"""
from __future__ import annotations

from typing import Dict, List, Sequence

from . import geometry as G
from .catalog import CATALOG

FIT_TEMPLATE = "{object}能放进{container}的第{level}层吗？"


def _level(scene: Dict, idx: int) -> Dict:
    for lv in scene["container"]["levels"]:
        if lv["index"] == idx:
            return lv
    raise KeyError(f"level {idx} not in {scene['scene_id']}")


def _panel_z(scene: Dict, name: str) -> float:
    for p in scene["container"]["panels"]:
        if p["name"] == name:
            return float(p["max"][2])
    raise KeyError(name)


def _yes_no(flag: bool) -> Dict[str, str]:
    return {"answer": "yes" if flag else "no", "answer_text": "能" if flag else "不能"}


# --------------------------------------------------------------------------- #
def solve_task(scene: Dict, objects: Dict[str, Dict], task: Dict) -> Dict:
    """Pure function: task params + scene geometry -> answer + evidence."""
    c = scene["container"]
    o = objects[task["object"]]
    size = o["size_cm"]
    label = o["label"]

    # ------------------------------- fit ---------------------------------- #
    if task["type"] == "fit":
        lv = _level(scene, task["level"])
        r = G.solve_fit(lv, size)
        strict = G.strict_rule_answer(lv, size)
        answer = r["answer"] if r["answer"] in ("yes", "no") else strict
        q = FIT_TEMPLATE.format(object=label, container=c["label"], level=lv["index"])
        cons = [
            {"name": "height", "clearance_cm": lv["clear_height_cm"], "object_cm": size[2],
             "margin_cm": r["margins_cm"]["height"]},
            {"name": "width", "clearance_cm": lv["clear_width_cm"], "object_cm": size[0],
             "margin_cm": r["margins_cm"]["width"]},
            {"name": "depth", "clearance_cm": lv["clear_depth_cm"], "object_cm": size[1],
             "margin_cm": r["margins_cm"]["depth"]},
        ]
        return {
            "template": "fit_shelf_v1",
            "question": q,
            "answer": answer,
            "answer_text": "能" if answer == "yes" else "不能",
            "hard_level": r["hard_level"],
            "evidence": {
                "constraints": cons,
                "binding_constraint": r["binding_constraint"],
                "min_margin_cm": r["min_margin_cm"],
                "rule": "any margin<=-1cm -> no; all margins>=+1cm -> yes; |margin|<1cm -> critical",
                "object_size_cm": {"width": size[0], "depth": size[1], "height": size[2]},
                "level_clear_cm": {"height": lv["clear_height_cm"], "width": lv["clear_width_cm"],
                                   "depth": lv["clear_depth_cm"]},
            },
        }

    # ----------------------------- measure -------------------------------- #
    if task["type"] == "measure":
        lv = _level(scene, task["level"])
        r = G.solve_measure(lv, size, task["kind"])
        d = r["diff_cm"]
        if r["kind"] == "height":
            rel = "高" if d > 0 else ("矮" if d < 0 else "一样高")
            q = (f"第{lv['index']}层的净高比{label}{rel}多少厘米？" if d != 0
                 else f"第{lv['index']}层的净高和{label}一样高吗？")
        else:
            rel = "宽" if d > 0 else ("窄" if d < 0 else "一样宽")
            q = (f"第{lv['index']}层开口比{label}{rel}多少厘米？" if d != 0
                 else f"第{lv['index']}层开口和{label}一样宽吗？")
        return {
            "template": f"measure_{r['kind']}_v1",
            "question": q,
            "answer": str(int(round(abs(d)))),
            "answer_value_cm": abs(d),
            "answer_signed_cm": round(d, 2),
            "answer_text": f"{abs(d):.0f} 厘米",
            "hard_level": "easy" if abs(d) >= 3 else "hard",
            "evidence": {
                "clearance_cm": r["clearance_cm"],
                "object_cm": r["object_cm"],
                "diff_cm": r["diff_cm"],
                "relation": r["relation"],
                "direction": "clearance_minus_object",
            },
        }

    # --------------------------- consequence ------------------------------ #
    if task["type"] == "consequence":
        kind = task["kind"]

        if kind == "door_swing":
            door = next(d for d in c["doors"] if d["name"] == task["door"])
            rect = G.rect_from_center(task["pose_xy"][0], task["pose_xy"][1], size[0], size[1])
            r = G.door_max_open_angle(door["hinge_xy"], door["width_cm"], rect, sign=door["sign"])
            ok = r["max_open_deg"] >= 89.5
            q = (f"把{label}放在{c['label']}左前方、距柜门约 20 厘米的地面上，"
                 f"左柜门还能完全打开吗？")
            return {
                "template": "consequence_door_swing_v1",
                "question": q,
                "answer": "yes" if ok else "no",
                "answer_text": "能" if ok else "不能",
                "hard_level": "hard" if r["max_open_deg"] < 60 else "easy",
                "evidence": {
                    "door": door["name"], "hinge_xy_cm": door["hinge_xy"], "door_radius_cm": door["width_cm"],
                    "object_footprint_cm": [round(v, 2) for v in rect],
                    "max_open_deg": r["max_open_deg"],
                    "blocked_from_deg": r["blocked_from_deg"],
                    "verdict": "door swing intersects the object" if not ok else "door swing is free",
                },
            }

        if kind == "outlet_coverage":
            outlet = c["outlet"]
            assert outlet is not None
            counter_z = _panel_z(scene, "counter_top")
            ox0, ox1 = outlet["x_range_cm"]
            oz0, oz1 = outlet["z_range_cm"]
            cx, cy = task["pose_xy"]
            obj_rect = (cx - size[0] / 2, cx + size[0] / 2, counter_z, counter_z + size[2])
            near_wall = (cy - size[1] / 2) <= 6.0
            cov = G.outlet_coverage((ox0, ox1, oz0, oz1), obj_rect) if near_wall else {"coverage": 0.0, "covered": False}
            ok = bool(cov["covered"])
            q = f"把{label}推到台面里侧、正对墙上的插座，会挡住插座吗？"
            return {
                "template": "consequence_outlet_v1",
                "question": q,
                "answer": "yes" if ok else "no",
                "answer_text": "会" if ok else "不会",
                "hard_level": "easy",
                "evidence": {
                    "outlet": outlet["name"],
                    "outlet_rect_xz_cm": [ox0, ox1, oz0, oz1],
                    "object_rect_xz_cm": [round(v, 2) for v in obj_rect],
                    "object_near_wall": near_wall,
                    "coverage": cov["coverage"],
                },
            }

        if kind == "stability":
            lv = _level(scene, task["level"])
            x0, x1, y0, y1 = lv["footprint_cm"]
            w, d, h = size
            front = y1 + task["overhang_cm"]
            obj_rect = (0 - w / 2, 0 + w / 2, front - d, front)
            com = (0.0, front - d / 2)
            r = G.stability((x0, x1, y0, y1), obj_rect, com)
            ok = not r["stable"]  # question asks "会翻倒吗"
            q = (f"把{label}放在{c['label']}第{lv['index']}层最前沿、外沿悬出 "
                 f"{task['overhang_cm']:.0f} 厘米，{label}会翻倒吗？")
            return {
                "template": "consequence_stability_v1",
                "question": q,
                "answer": "yes" if ok else "no",
                "answer_text": "会" if ok else "不会",
                "hard_level": "hard" if abs(r["margin_cm"]) < 5 else "easy",
                "evidence": {
                    "level": lv["index"], "support_rect_cm": [x0, x1, y0, y1],
                    "object_footprint_cm": [round(v, 2) for v in obj_rect],
                    "overhang_cm": task["overhang_cm"],
                    "com_xy_cm": r["com_xy"], "com_margin_cm": r["margin_cm"],
                    "support_rect_effective_cm": r["support_rect"],
                },
            }

        if kind == "top_access":
            lv = _level(scene, task["level"])
            r = G.top_access(lv["clear_height_cm"], size[2], task.get("need_cm", 10.0))
            ok = r["accessible"]
            q = f"{label}放到{c['label']}第{lv['index']}层后，还能从上方伸手取出吗？"
            return {
                "template": "consequence_top_access_v1",
                "question": q,
                "answer": "yes" if ok else "no",
                "answer_text": "能" if ok else "不能",
                "hard_level": "hard" if abs(r["spare_cm"] - r["need_cm"]) < 3 else "easy",
                "evidence": {"level": lv["index"], "clear_height_cm": lv["clear_height_cm"],
                             "object_height_cm": size[2], "spare_cm": r["spare_cm"],
                             "need_cm": r["need_cm"]},
            }

        if kind == "fork_entry":
            gap = c.get("fork_gap_cm")
            r = G.fork_entry(gap, task.get("fork_thickness_cm", 10.0))
            ok = r["entry_ok"]
            q = (f"{label}要叉入{c['label']}第1层，叉车货叉厚 {r['need_cm']:.0f} 厘米，"
                 f"叉车能插进去吗？")
            return {
                "template": "consequence_fork_entry_v1",
                "question": q,
                "answer": "yes" if ok else "no",
                "answer_text": "能" if ok else "不能",
                "hard_level": "hard" if abs(r["gap_cm"] - r["need_cm"]) < 3 else "easy",
                "evidence": {"gap_cm": r["gap_cm"], "need_cm": r["need_cm"],
                             "spare_cm": round(r["gap_cm"] - r["need_cm"], 2)},
            }

        raise ValueError(kind)

    raise ValueError(task["type"])


# --------------------------------------------------------------------------- #
def build_qa(scene: Dict, objects: List[Dict], tasks: List[Dict]) -> List[Dict]:
    by_id = {o["obj_id"]: o for o in objects}
    imgs = [f"render/rgb_{i:04d}.png" for i in range(len(scene["cameras"]))]
    cam_meta = [f"render/{c_['id']}.json" for c_ in scene["cameras"]]
    out = []
    prefix = "kitchen" if scene["scene_id"].startswith("kitchen") else "warehouse"
    for i, task in enumerate(tasks, start=1):
        sol = solve_task(scene, by_id, task)
        rec = {
            "qid": f"{prefix}_q{i:02d}",
            "scene_id": scene["scene_id"],
            "type": task["type"],
            "subtype": task.get("kind"),
            "template": sol["template"],
            "question": sol["question"],
            "answer": sol["answer"],
            "answer_text": sol["answer_text"],
            "evidence": sol["evidence"],
            "hard_level": sol["hard_level"],
            "unit": "cm",
            "params": {k: v for k, v in task.items() if k != "bucket"},
            "images": imgs,
            "camera_params": cam_meta,
        }
        if "bucket" in task:
            rec["bucket"] = task["bucket"]
        if "answer_value_cm" in sol:
            rec["answer_value_cm"] = sol["answer_value_cm"]
            rec["answer_signed_cm"] = sol["answer_signed_cm"]
        out.append(rec)
    return out
