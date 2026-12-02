#!/usr/bin/env python
"""Step 1: write out/<scene>/scene.json + objects.json from the parametric spec."""
from __future__ import annotations

import os
import sys
from copy import deepcopy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from spatialfit.catalog import CATALOG, validate_catalog
from spatialfit.spec import PLACEMENTS, all_scenes
from spatialfit.util import jdump


def build_objects(scene) -> list:
    objs = []
    for i, pl in enumerate(PLACEMENTS[scene["scene_id"]]):
        cat = CATALOG[pl["obj_id"]]
        w, d, h = cat["size"]
        cx, cy, cz = pl["center_cm"]
        objs.append({
            "obj_id": pl["obj_id"],
            "instance_id": f"{pl['obj_id']}_{i}",
            "category": pl["obj_id"],
            "label": cat["label"],
            "label_en": cat["label_en"],
            "rigid": cat["rigid"],
            "size_cm": [w, d, h],
            "color_rgb": cat["color"],
            "parts": deepcopy(cat["parts"]),
            "pose": {
                "center_cm": [cx, cy, cz],
                "rpy_deg": [0.0, 0.0, 0.0],
                "note": "pose is only the rendered stage pose, never used as an answer",
            },
            "bbox_cm": {"min": [cx - w / 2, cy - d / 2, cz - h / 2],
                        "max": [cx + w / 2, cy + d / 2, cz + h / 2]},
            "role": pl["role"],
            "support": pl["support"],
            "movable": True,
        })
    return objs


def main():
    validate_catalog()
    out_root = os.path.join(ROOT, "out")
    for scene in all_scenes():
        d = os.path.join(out_root, scene["scene_id"])
        os.makedirs(d, exist_ok=True)
        jdump(scene, os.path.join(d, "scene.json"))
        objs = build_objects(scene)
        jdump(objs, os.path.join(d, "objects.json"))
        print(f"[01] {scene['scene_id']}: {len(scene['container']['levels'])} levels, "
              f"{len(objs)} objects -> {d}")


if __name__ == "__main__":
    main()
