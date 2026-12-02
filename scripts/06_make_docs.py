#!/usr/bin/env python
"""Step 6: build human-readable docs from the generated artefacts.

Produces:
    docs/QA_preview.md            all 30 questions, answers + one-line evidence
    docs/renders/<scene>_views.png 3-view contact sheet per scene

Run:
    /disk/chenlt/envs/spatialfit/bin/python scripts/06_make_docs.py
"""
from __future__ import annotations

import hashlib
import json
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
DOCS = os.path.join(ROOT, "docs")
RENDERS = os.path.join(DOCS, "renders")


def jload(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def jl_read(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def evidence_line(rec):
    ev = rec["evidence"]
    t = rec["type"]
    if t == "fit":
        cs = {c["name"]: c["margin_cm"] for c in ev["constraints"]}
        return (f"最小余量 {ev['min_margin_cm']:+.1f} cm（{ev['binding_constraint']}）／"
                f"高 {cs['height']:+.1f} · 宽 {cs['width']:+.1f} · 深 {cs['depth']:+.1f}")
    if t == "measure":
        return (f"{ev['clearance_cm']:.0f} cm − {ev['object_cm']:.0f} cm = "
                f"{ev['diff_cm']:+.0f} cm")
    k = rec["subtype"]
    if k == "door_swing":
        return f"柜门最大开启 {ev['max_open_deg']:.1f}°（≥90° 才算完全打开）"
    if k == "outlet_coverage":
        return f"插座遮挡率 {ev['coverage']*100:.0f}%（≥50% 判为挡住）"
    if k == "stability":
        return f"重心到支撑边缘余量 {ev['com_margin_cm']:+.1f} cm（<0 判为翻倒）"
    if k == "top_access":
        return f"顶部剩余 {ev['spare_cm']:.0f} cm，需要 {ev['need_cm']:.0f} cm"
    if k == "fork_entry":
        return f"叉车间隙 {ev['gap_cm']:.0f} cm，货叉厚 {ev['need_cm']:.0f} cm"
    return ""


TYPE_CN = {"fit": "Fit 适配", "measure": "Measure 测量", "consequence": "Consequence 后果"}
ANS_CN = {"yes": "能 / 是", "no": "不能 / 否"}


def build_markdown():
    recs = jl_read(os.path.join(OUT, "qa_all.jsonl"))
    stats = jload(os.path.join(OUT, "qa_stats.json"))
    scenes = [
        ("kitchen_001", "场景 A · 厨房橱柜", "三层净高 28 / 34 / 40 cm，净开口宽 76 cm（三层相同）"),
        ("warehouse_001", "场景 B · 仓储货架", "两层净高 32 / 45 cm，开口宽 100 cm，叉车入叉净空 12 cm"),
    ]
    lines = []
    lines.append("# SpatialFit POC · 30 题 QA 预览\n")
    lines.append("> 本文件由 `scripts/06_make_docs.py` 自动生成。**答案全部由 "
                 "`spatialfit/geometry.py` 依据 `scene.json`/`objects.json` 中的物理尺寸推导**，"
                 "并由 `scripts/05_evaluate.py` 独立复算校验。\n")
    lines.append(f"总计 **{stats['total']}** 题：Fit {stats['by_type']['fit']} · "
                 f"Measure {stats['by_type']['measure']} · Consequence {stats['by_type']['consequence']}；"
                 f"每个场景 15 题（8 Fit + 4 Measure + 3 Consequence）。\n")
    lines.append("Fit 分桶（全量）：正例 6 · 负例 6 · 临界 4。\n")

    for sid, title, sub in scenes:
        srecs = [r for r in recs if r["scene_id"] == sid]
        scene = jload(os.path.join(OUT, sid, "scene.json"))
        lines.append(f"\n## {title}\n")
        lines.append(f"{sub}。三视角渲染见 `docs/renders/{sid}_views.png`。\n")
        for t in ("fit", "measure", "consequence"):
            tr = [r for r in srecs if r["type"] == t]
            lines.append(f"\n### {TYPE_CN[t]}（{len(tr)}）\n")
            lines.append("| # | 问题 | 答案 | 难度 | 依据 |")
            lines.append("|---|---|---|---|---|")
            for r in tr:
                ans = r["answer_text"]
                extra = ""
                if t == "fit":
                    extra = f" `{r.get('bucket','')}`"
                lines.append(f"| {r['qid']} | {r['question']} | **{ans}**{extra} | "
                             f"{r['hard_level']} | {evidence_line(r)} |")
    md = "\n".join(lines) + "\n"
    with open(os.path.join(DOCS, "QA_preview.md"), "w", encoding="utf-8") as f:
        f.write(md)
    print("[06] wrote docs/QA_preview.md")


def contact_sheet(sid, roles):
    imgs = [Image.open(os.path.join(OUT, sid, "render", f"rgb_{i:04d}.png")).convert("RGB")
            for i in range(3)]
    panel_w, panel_h = 640, 480
    pad, top = 18, 54
    W = 3 * panel_w + 4 * pad
    H = top + panel_h + pad
    canvas = Image.new("RGB", (W, H), (245, 245, 245))
    draw = ImageDraw.Draw(canvas)
    title_f = _font(34)
    label_f = _font(24)
    draw.text((pad, 10), f"{sid}", fill=(20, 20, 20), font=title_f)
    for i, im in enumerate(imgs):
        x = pad + i * (panel_w + pad)
        canvas.paste(im.resize((panel_w, panel_h), Image.LANCZOS), (x, top))
        draw.rectangle([x, top, x + panel_w - 1, top + panel_h - 1], outline=(180, 180, 180))
        draw.text((x + 8, top + 8), f"cam_{i} · {roles[i]}", fill=(255, 255, 255),
                  font=label_f, stroke_width=2, stroke_fill=(0, 0, 0))
    os.makedirs(RENDERS, exist_ok=True)
    out = os.path.join(RENDERS, f"{sid}_views.png")
    canvas.save(out)
    print("[06] wrote", os.path.relpath(out, ROOT))


def build_manifest():
    """Write docs/artifact_manifest.json: path, bytes and sha256 for code + artefacts."""
    roots = [
        os.path.join(ROOT, "spatialfit"),
        os.path.join(ROOT, "scripts"),
        os.path.join(ROOT, "docs"),
        os.path.join(ROOT, "out"),
    ]
    top_files = [os.path.join(ROOT, "README.md"),
                 os.path.join(ROOT, "空间适配数据集-SpatialFit.md")]
    files = []
    for base in roots:
        for dirpath, dirs, names in os.walk(base):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in names:
                files.append(os.path.join(dirpath, name))
    files += [f for f in top_files if os.path.exists(f)]
    entries = []
    for path in files:
        rel = os.path.relpath(path, ROOT)
        if rel == "docs/artifact_manifest.json" or rel.endswith(".pyc"):
            continue
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        entries.append({"path": rel, "bytes": os.path.getsize(path), "sha256": h.hexdigest()})
    entries.sort(key=lambda e: e["path"])
    manifest = {
        "root": os.path.basename(ROOT),
        "n_files": len(entries),
        "total_bytes": sum(e["bytes"] for e in entries),
        "files": entries,
    }
    with open(os.path.join(DOCS, "artifact_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f"[06] wrote docs/artifact_manifest.json ({len(entries)} files, "
          f"{manifest['total_bytes']/1e6:.1f} MB)")


def main():
    os.makedirs(DOCS, exist_ok=True)
    build_markdown()
    for sid in ("kitchen_001", "warehouse_001"):
        scene = jload(os.path.join(OUT, sid, "scene.json"))
        roles = [c["role"] for c in scene["cameras"]]
        contact_sheet(sid, roles)
    build_manifest()


if __name__ == "__main__":
    main()
