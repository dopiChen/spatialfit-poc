#!/usr/bin/env python
"""Step 2: PyBullet cross-check of every Fit answer + stability consequences."""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from spatialfit.physics import run_scene
from spatialfit.util import jdump, jload, jl_read


def main():
    out_root = os.path.join(ROOT, "out")
    for sid in ("kitchen_001", "warehouse_001"):
        d = os.path.join(out_root, sid)
        scene = jload(os.path.join(d, "scene.json"))
        objects = jload(os.path.join(d, "objects.json"))
        qa = jl_read(os.path.join(d, "qa.jsonl"))
        rep = run_scene(scene, objects, qa)
        jdump(rep, os.path.join(d, "collision_report.json"))
        s = rep["summary"]
        print(f"[02] {sid}: fit {s['fit_consistent']}/{s['fit_total']} consistent | "
              f"stability {s['consequence_consistent']}/{s['consequence_total']}")
        for c in rep["fit_cases"]:
            flag = "OK " if c["consistent"] else "XX "
            print(f"     {flag}{c['qid']} {c['object']}@L{c['level']} expected={c['expected']:3s} "
                  f"observed={c['observed']:3s} pen={c['place']['max_penetration_cm']:.2f}cm "
                  f"tilt={c['place']['tilt_deg']:.1f}deg block={c['insertion']['insertion_blocked']}")
        for c in rep["consequence_cases"]:
            print(f"     {'OK ' if c['matches_answer'] else 'XX '}{c['qid']} stability "
                  f"tilt={c['tilt_deg']:.1f}deg stable={c['physically_stable']}")


if __name__ == "__main__":
    main()
