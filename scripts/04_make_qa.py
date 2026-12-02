#!/usr/bin/env python
"""Step 4: generate qa.jsonl (8 Fit + 4 Measure + 3 Consequence per scene)."""
from __future__ import annotations

import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from spatialfit.spec import TASKS, all_scenes
from spatialfit.tasks import build_qa
from spatialfit.util import jdump, jl_write, jload


def main():
    out_root = os.path.join(ROOT, "out")
    everything = []
    for scene in all_scenes():
        d = os.path.join(out_root, scene["scene_id"])
        objects = jload(os.path.join(d, "objects.json"))
        qa = build_qa(scene, objects, TASKS[scene["scene_id"]])
        jl_write(qa, os.path.join(d, "qa.jsonl"))
        cnt = Counter(q["type"] for q in qa)
        buckets = Counter(q.get("bucket") for q in qa if q["type"] == "fit")
        hard = Counter(q["hard_level"] for q in qa)
        print(f"[04] {scene['scene_id']}: {len(qa)} questions {dict(cnt)} | fit buckets {dict(buckets)} | hard {dict(hard)}")
        everything.extend(qa)
    jl_write(everything, os.path.join(out_root, "qa_all.jsonl"))
    stats = {
        "total": len(everything),
        "by_type": dict(Counter(q["type"] for q in everything)),
        "by_scene": dict(Counter(q["scene_id"] for q in everything)),
        "fit_buckets": dict(Counter(q.get("bucket") for q in everything if q["type"] == "fit")),
        "hard_levels": dict(Counter(q["hard_level"] for q in everything)),
    }
    jdump(stats, os.path.join(out_root, "qa_stats.json"))
    print("[04] total:", stats["total"], stats["by_type"])


if __name__ == "__main__":
    main()
