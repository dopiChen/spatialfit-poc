#!/usr/bin/env python
"""Step 8: build the Qwen3-VL zero-shot baseline report.

Outputs (all under report/):
  VLM_BASELINE.md      full Chinese report, relative image links
  VLM_BASELINE.html    self-contained HTML (images embedded as base64)
  vlm_summary.json     machine-readable accuracy table
  assets/              contact sheets, spec schematics, example crops

Run with any Python that has Pillow (the spatialfit env is fine):
  /disk/chenlt/envs/spatialfit/bin/python scripts/08_vlm_report.py
"""
from __future__ import annotations

import base64
import glob
import html
import json
import shutil
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"
REPORT = ROOT / "report"
ASSETS = REPORT / "assets"

FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONT_B = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"

RUN_ORDER = ["qwen3vl-2b_image", "qwen3vl-2b_image512", "qwen3vl-2b_meta",
             "qwen3vl-4b_image", "qwen3vl-4b_meta"]
RUN_LABEL = {
    "qwen3vl-2b_image":    ("Qwen3-VL-2B", "3 视图 · 768"),
    "qwen3vl-2b_image512": ("Qwen3-VL-2B", "3 视图 · 512"),
    "qwen3vl-2b_meta":     ("Qwen3-VL-2B", "1 视图 + 尺寸"),
    "qwen3vl-4b_image":    ("Qwen3-VL-4B", "3 视图 · 512"),
    "qwen3vl-4b_meta":     ("Qwen3-VL-4B", "1 视图 + 尺寸"),
}

RES_EDGE = {"qwen3vl-2b_image": 768, "qwen3vl-2b_image512": 512,
            "qwen3vl-4b_image": 512}


def short_label(t: str) -> str:
    m = "2B" if "2b" in t else "4B"
    if "image" in t:
        return f"{m}·图{RES_EDGE.get(t, 768)}"
    return f"{m}·尺"


TYPE_CN = {"fit": "Fit 适配", "measure": "Measure 测量", "consequence": "Consequence 后果"}
BUCKET_CN = {"positive": "正例", "negative": "负例", "critical": "临界"}
SCENE_CN = {"kitchen_001": "厨房橱柜", "warehouse_001": "仓储货架"}

EXAMPLES = [
    dict(qid="kitchen_q02", view="render/rgb_0001.png", tag="易正例 · 高度余量 +8 cm",
         why="汤锅 28×25×26 cm，第 2 层净空 76×38×34 cm，三向余量 +48 / +13 / +8 cm，全部 ≥ +1 cm → 能。"),
    dict(qid="kitchen_q04", view="render/rgb_0001.png", tag="高度负例 · 余量 −16 cm",
         why="保温壶高 44 cm，第 1 层净高只有 28 cm，高度余量 −16 cm ≤ −1 cm → 不能。像素上它只是个“瓶子”，不给尺寸很难判断。"),
    dict(qid="warehouse_q08", view="render/rgb_0000.png", tag="多约束负例 · 宽 −10 / 深 −20 cm",
         why="托盘 110×80×30 cm；第 1 层净空 100×60×32 cm，宽 −10 cm、深 −20 cm（叉车入叉净空仅 12 cm，30 cm 高的托盘也进不去）→ 不能。"),
    dict(qid="warehouse_q13", view="render/rgb_0000.png", tag="失稳后果题 · 悬出 30 cm",
         why="泡沫箱外沿悬出 30 cm，重心投影越过支撑面前缘（余量 −1.0 cm）→ 会翻倒；PyBullet 实测倾斜 27.3°。"),
]


# ---------------------------------------------------------------- stats
def wilson(k, n, z=1.96):
    if n == 0:
        return 0.0, 0.0
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / den
    return max(0.0, c - h), min(1.0, c + h)


def stats(rows):
    n = len(rows)
    c = sum(r["correct"] for r in rows)
    by_type = defaultdict(lambda: [0, 0])
    by_scene = defaultdict(lambda: [0, 0])
    by_bucket = defaultdict(lambda: [0, 0])
    for r in rows:
        by_type[r["type"]][0] += r["correct"]
        by_type[r["type"]][1] += 1
        by_scene[r["scene_id"]][0] += r["correct"]
        by_scene[r["scene_id"]][1] += 1
        if r.get("bucket"):
            by_bucket[r["bucket"]][0] += r["correct"]
            by_bucket[r["bucket"]][1] += 1
    lo, hi = wilson(c, n)
    return dict(n=n, correct=c, acc=c / n, ci=(lo, hi),
                by_type=dict(by_type), by_scene=dict(by_scene),
                by_bucket=dict(by_bucket),
                fit_confusion=Counter((r["gt"], str(r["pred"]))
                                      for r in rows if r["type"] == "fit"))


# ---------------------------------------------------------------- images
def save_jpg(src, dst, width):
    im = Image.open(src).convert("RGB")
    if im.width > width:
        s = width / im.width
        im = im.resize((width, int(im.height * s)), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, "JPEG", quality=88)
    return dst


def draw_schematic(scene_id, dst):
    sc = json.load(open(OUT / scene_id / "scene.json"))
    c = sc["container"]
    W, D, H = c["outer_size_cm"]
    levels = c["levels"]
    open_w = c["opening_width_cm"]
    cw, ch = 1000, 660
    img = Image.new("RGB", (cw, ch), (250, 250, 247))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 20)
    fb = ImageFont.truetype(FONT_B, 26)
    fs = ImageFont.truetype(FONT, 18)

    name = "场景 A · 厨房橱柜" if scene_id.startswith("kitchen") else "场景 B · 仓储货架"
    d.text((36, 24), name, font=fb, fill=(25, 25, 25))
    d.text((36, 58), f"外廓 {W:g}×{D:g}×{H:g} cm　开口宽 {open_w:g} cm　{len(levels)} 层",
           font=fs, fill=(90, 90, 90))

    ml, mb, mt = 70, 64, 100
    s = min((cw - ml - 320) / W, (ch - mb - mt) / H)
    x0 = ml
    yb = ch - mb
    yt = yb - H * s
    d.rectangle([x0, yt, x0 + W * s, yb], outline=(45, 45, 45), width=3)

    pal = [(255, 214, 165), (166, 214, 255), (196, 236, 186), (231, 201, 240)]
    for i, lv in enumerate(levels):
        x1 = x0 + (W - open_w) / 2 * s
        x2 = x1 + open_w * s
        y1 = yb - lv["z_ceiling_cm"] * s
        y2 = yb - lv["z_floor_cm"] * s
        d.rectangle([x1, y1, x2, y2], fill=pal[i % len(pal)],
                    outline=(120, 120, 120), width=2)
        lx = x0 + W * s + 16
        d.text((lx, (y1 + y2) / 2 - 26),
               f"第 {lv['index']} 层", font=f, fill=(30, 30, 30))
        d.text((lx, (y1 + y2) / 2 + 2),
               f"净高 {lv['clear_height_cm']:g} cm", font=f, fill=(30, 30, 30))
        d.text((lx, (y1 + y2) / 2 + 30),
               f"{lv['clear_width_cm']:g}×{lv['clear_depth_cm']:g} cm",
               font=fs, fill=(105, 105, 105))

    # height dimension on the left
    ax = x0 - 26
    d.line([ax, yt, ax, yb], fill=(150, 60, 60), width=2)
    for yy in (yt, yb):
        d.line([ax - 6, yy, ax + 6, yy], fill=(150, 60, 60), width=2)
    d.text((x0 - 60, (yt + yb) / 2 - 10), f"{H:g}", font=fs, fill=(150, 60, 60))

    # opening width dimension at the bottom
    x1 = x0 + (W - open_w) / 2 * s
    x2 = x1 + open_w * s
    yy = yb + 24
    d.line([x1, yy, x2, yy], fill=(60, 110, 160), width=2)
    for xx in (x1, x2):
        d.line([xx, yy - 6, xx, yy + 6], fill=(60, 110, 160), width=2)
    d.text(((x1 + x2) / 2 - 46, yy + 6), f"开口 {open_w:g} cm", font=fs, fill=(60, 110, 160))

    dst.parent.mkdir(parents=True, exist_ok=True)
    img.save(dst)
    return dst


def b64(path, mime="image/jpeg"):
    return f"data:{mime};base64," + base64.b64encode(Path(path).read_bytes()).decode()


def b64_video(path):
    return "data:video/mp4;base64," + base64.b64encode(Path(path).read_bytes()).decode()


# ---------------------------------------------------------------- main
def main():
    ASSETS.mkdir(parents=True, exist_ok=True)
    qa = {r["qid"]: r for r in (json.loads(l) for l in open(OUT / "qa_all.jsonl"))}

    runs, summaries = {}, {}
    for tag in RUN_ORDER:
        p = REPORT / f"preds_{tag}.jsonl"
        if not p.exists():
            continue
        runs[tag] = [json.loads(l) for l in open(p)]
        sp = p.with_suffix(".summary.json")
        summaries[tag] = json.load(open(sp)) if sp.exists() else {}
    tags = [t for t in RUN_ORDER if t in runs]
    stats_by = {t: stats(runs[t]) for t in tags}
    pred_by = {t: {r["qid"]: r for r in runs[t]} for t in tags}

    # assets
    save_jpg(ROOT / "docs/renders/kitchen_001_views.png", ASSETS / "scene_kitchen_views.jpg", 1600)
    save_jpg(ROOT / "docs/renders/warehouse_001_views.png", ASSETS / "scene_warehouse_views.jpg", 1600)
    draw_schematic("kitchen_001", ASSETS / "spec_kitchen.png")
    draw_schematic("warehouse_001", ASSETS / "spec_warehouse.png")

    ex_assets = {}
    for ex in EXAMPLES:
        qid = ex["qid"]
        rec = qa[qid]
        dst = ASSETS / f"ex_{qid}.jpg"
        save_jpg(OUT / rec["scene_id"] / ex["view"], dst, 900)
        ex_assets[qid] = dst

    # optional walkthrough videos from scripts/09_render_video.py
    videos, video_desc = {}, {}
    for sid in ("kitchen_001", "warehouse_001"):
        src = OUT / sid / "video" / f"{sid}_walkthrough.mp4"
        if not src.exists():
            continue
        shutil.copy2(src, ASSETS / src.name)
        videos[sid] = src
        m = {}
        mp = OUT / sid / "video" / "meta.json"
        if mp.exists():
            m = json.load(open(mp))
        video_desc[sid] = (f"{m.get('n_frames', 72)} 帧 @{m.get('fps', 12):g} fps · "
                           f"{m.get('duration_s', 6.0):g} s · "
                           f"{m.get('width', 960)}×{m.get('height', 720)}")

    # machine-readable summary
    summary = {}
    for t in tags:
        st = stats_by[t]
        summary[t] = {
            "model": RUN_LABEL[t][0], "input": RUN_LABEL[t][1],
            "n": st["n"], "correct": st["correct"], "accuracy": round(st["acc"], 4),
            "ci95": [round(st["ci"][0], 4), round(st["ci"][1], 4)],
            "by_type": {k: f"{v[0]}/{v[1]}" for k, v in st["by_type"].items()},
            "by_scene": {k: f"{v[0]}/{v[1]}" for k, v in st["by_scene"].items()},
            "by_bucket": {k: f"{v[0]}/{v[1]}" for k, v in st["by_bucket"].items()},
            "fit_confusion": {f"gt={a},pred={b}": c for (a, b), c in st["fit_confusion"].items()},
            "total_s": summaries[t].get("total_s"),
        }
    json.dump(summary, open(REPORT / "vlm_summary.json", "w"), ensure_ascii=False, indent=2)

    # ------------------------------------------------------------ markdown
    L = []
    A = L.append
    A("# SpatialFit POC · Qwen3-VL 基线报告\n")
    A("> 零样本图像基线 + 尺寸提示消融（meta）\n")
    A("> 数据集：`out/qa_all.jsonl`（2 场景 × 15 题，共 30 题）　"
      "模型：本机 Qwen3-VL（2B / 4B）　推断：`scripts/07_vlm_baseline.py`　"
      "生成：`scripts/08_vlm_report.py`\n")

    A("## 0. 结论（先看这里）\n")
    best = max(tags, key=lambda t: stats_by[t]["acc"])
    accs = [stats_by[t]["acc"] for t in tags]
    img = lambda t: stats_by[t]["acc"]
    best_acc = max(accs)
    best_labels = [f"{RUN_LABEL[t][0]}（{RUN_LABEL[t][1]}）" for t in tags
                   if abs(stats_by[t]["acc"] - best_acc) < 1e-9]
    A(f"- {len(tags)} 组设置总准确率 **{min(accs)*100:.1f}% – {max(accs)*100:.1f}%**，"
      f"最高为 {'、'.join(best_labels)} {best_acc*100:.1f}%。"
      "远未饱和，按 idea 文档验收标准第 4 条，**说明任务对现成 VLM 有信号**。")
    m2i, m4i = stats_by["qwen3vl-2b_image512"], stats_by["qwen3vl-4b_image"]
    m2m, m4m = stats_by["qwen3vl-2b_meta"], stats_by["qwen3vl-4b_meta"]
    A(f"- **Measure 最弱**：图像模式下 2B 仅 {m2i['by_type']['measure'][0]}/8、"
      f"4B 仅 {m4i['by_type']['measure'][0]}/8；补上尺寸后也只到 "
      f"{m2m['by_type']['measure'][0]}/8、{m4m['by_type']['measure'][0]}/8，"
      "细粒度厘米读数仍是瓶颈。")
    neg2 = m2m["by_bucket"]["negative"]
    neg4 = m4m["by_bucket"]["negative"]
    A(f"- **给尺寸反而触发 yes 偏置**：meta 模式下两个模型对 16 道 Fit 几乎全答“能”，"
      f"Fit 负例仅 {neg2[0]}/{neg2[1]} 与 {neg4[0]}/{neg4[1]}；"
      "它们并没有真正执行“余量 ≤ −1 cm 则不能”的规则。")
    if "qwen3vl-2b_image512" in stats_by and "qwen3vl-4b_image" in stats_by:
        a2, a4 = img("qwen3vl-2b_image512"), img("qwen3vl-4b_image")
        A(f"- **4B 没有稳定优于 2B**：同为 512 px 时 2B {a2*100:.1f}% vs 4B {a4*100:.1f}%；"
          f"meta 模式两者均为 {stats_by['qwen3vl-2b_meta']['acc']*100:.1f}%。"
          "30 题样本下 95% CI 约 ±17–18 个百分点，几分的差异不具统计显著性。")
    else:
        A("- **4B 没有稳定优于 2B**：图像模式 36.7% vs 40.0%，meta 模式两者同为 50.0%；"
          "30 题样本下 95% CI 约 ±17–18 个百分点，几分的差异不具统计显著性。")
    A("")

    A("## 1. 实验设置\n")
    A("| 项 | 设置 |")
    A("|---|---|")
    A("| 模型 | Qwen3-VL-2B-Instruct（`/disk/guozh/huggingface/...`）、"
      "Qwen3-VL-4B-Instruct（`/disk/zhangzy/models/...`） |")
    A("| 精度 / 解码 | bfloat16，greedy（`do_sample=False`），`max_new_tokens=16` |")
    A("| 图像模式 | 3 个视角（wide / container / oblique）；2B 跑 768 px 与 512 px 两档，"
      "4B 因共享 GPU 显存只能跑 512 px；**2B-512 是与 4B 同分辨率的控制组** |")
    A("| 尺寸模式（meta） | 只用 container 视角 + 物体/层净空尺寸文本（Fit/Measure） |")
    A("| 硬件 | NVIDIA RTX 4090（共享机器，4B 图像模式因显存紧张曾用 CPU offload） |")
    A("")
    A("提示词（Fit，图像模式）：\n")
    A("```text")
    A("你是一个空间推理助手。请观察图片，判断下面的物体能否放进指定层。")
    A("问题：{object}能放进{container}的第{level}层吗？")
    A("只回答“能”或“不能”，不要解释。")
    A("```\n")
    A("Measure 要求“只回答一个数字（厘米）”；Consequence 按问句要求“会/不会”或“能/不能”。"
      "meta 模式额外给出物体尺寸、层净空和判定规则，用来区分**感知失败**与**推理失败**。\n")

    A("## 2. 场景可视化\n")
    A("### 场景 A · 厨房橱柜（三层净高 28 / 34 / 40 cm）\n")
    A("![厨房三视角](assets/scene_kitchen_views.jpg)\n")
    A("![厨房规格](assets/spec_kitchen.png)\n")
    A("外廓 80×40×115 cm，净开口宽 76 cm、净深 38 cm；含左右双开门与墙面插座，"
      "用于 door-swing / outlet 两类后果题。\n")
    A("### 场景 B · 仓储货架（两层净高 32 / 45 cm，开口宽 100 cm）\n")
    A("![货架三视角](assets/scene_warehouse_views.jpg)\n")
    A("![货架规格](assets/spec_warehouse.png)\n")
    A("外廓 120×60×150 cm，净开口宽 100 cm、净深 60 cm；底层离地 12 cm 作为叉车入叉净空。\n")
    if videos:
        A("### 视频漫游 demo（VSI-Bench 风格）\n")
        A("相机沿 5 个关键帧做 Catmull-Rom 平滑推进，逐帧渲染后用 ffmpeg 编码 H.264；"
          "每帧内参 K 与外参 cam2world 同步写入 `out/<scene>/video/cameras.jsonl`。\n")
        A("| 场景 | 视频 | 参数 |")
        A("|---|---|---|")
        for sid, cap in (("kitchen_001", "厨房橱柜"), ("warehouse_001", "仓储货架")):
            if sid in videos:
                A(f"| {cap} | [{videos[sid].name}](assets/{videos[sid].name}) | {video_desc[sid]} |")
        A("")
        A("> 该 demo 只验证视频链路（BlenderProc 能出 VSI-Bench 式漫游视频）。"
          "真正对齐 VSI-Bench 还需要 30–60 s 的多房间轨迹、手持抖动与视频级 QA。\n")

    A("## 3. 示例问题\n")
    for i, ex in enumerate(EXAMPLES, 1):
        rec = qa[ex["qid"]]
        n_ok = sum(1 for t in tags
                   if pred_by[t].get(rec["qid"], {}).get("correct"))
        A(f"### 示例 {i} · `{rec['qid']}`（{ex['tag']}）· 本次答对 {n_ok}/{len(tags)}\n")
        A(f"![示例图](assets/ex_{rec['qid']}.jpg)\n")
        A(f"**问题**：{rec['question']}\n")
        A(f"**真值**：`{rec['answer']}`（{rec['answer_text']}）\n")
        A(f"**依据**：{ex['why']}\n")
        A("| 模型 | 输入 | 预测 | 结果 |")
        A("|---|---|---|---|")
        for t in tags:
            p = pred_by[t].get(rec["qid"])
            if not p:
                continue
            mark = "✅" if p["correct"] else "❌"
            ps = p["pred"] if p["pred"] is not None else "—"
            A(f"| {RUN_LABEL[t][0]} | {RUN_LABEL[t][1]} | `{ps}` | {mark} |")
        A("")

    A("## 4. 结果总表\n")
    A("| 模型 | 输入 | 总准确率 | 95% CI | Fit | Measure | Consequence |")
    A("|---|---|---|---|---|---|---|")
    for t in tags:
        st = stats_by[t]
        lo, hi = st["ci"]
        A(f"| {RUN_LABEL[t][0]} | {RUN_LABEL[t][1]} | "
          f"**{st['acc']*100:.1f}%** ({st['correct']}/{st['n']}) | "
          f"{lo*100:.0f}–{hi*100:.0f}% | "
          f"{st['by_type'].get('fit',[0,0])[0]}/{st['by_type'].get('fit',[0,0])[1]} | "
          f"{st['by_type'].get('measure',[0,0])[0]}/{st['by_type'].get('measure',[0,0])[1]} | "
          f"{st['by_type'].get('consequence',[0,0])[0]}/{st['by_type'].get('consequence',[0,0])[1]} |")
    A("")
    A("### 按场景\n")
    A("| 运行 | 厨房橱柜 | 仓储货架 |")
    A("|---|---|---|")
    for t in tags:
        st = stats_by[t]
        k = st["by_scene"].get("kitchen_001", [0, 0])
        w = st["by_scene"].get("warehouse_001", [0, 0])
        A(f"| {RUN_LABEL[t][0]} · {RUN_LABEL[t][1]} | {k[0]}/{k[1]} | {w[0]}/{w[1]} |")
    A("")
    A("### Fit 分桶（全量 6 正 / 6 负 / 4 临界）\n")
    A("| 运行 | 正例 | 负例 | 临界 |")
    A("|---|---|---|---|")
    for t in tags:
        st = stats_by[t]
        b = st["by_bucket"]
        A(f"| {RUN_LABEL[t][0]} · {RUN_LABEL[t][1]} | "
          f"{b.get('positive',[0,0])[0]}/{b.get('positive',[0,0])[1]} | "
          f"{b.get('negative',[0,0])[0]}/{b.get('negative',[0,0])[1]} | "
          f"{b.get('critical',[0,0])[0]}/{b.get('critical',[0,0])[1]} |")
    A("")
    A("### Fit 混淆矩阵（行=真值，列=预测）\n")
    A("| 运行 | 真能→答能 | 真能→答不能 | 真不能→答能 | 真不能→答不能 |")
    A("|---|---|---|---|---|")
    for t in tags:
        cm = stats_by[t]["fit_confusion"]
        A(f"| {RUN_LABEL[t][0]} · {RUN_LABEL[t][1]} | "
          f"{cm.get(('yes','yes'),0)} | {cm.get(('yes','no'),0)} | "
          f"{cm.get(('no','yes'),0)} | {cm.get(('no','no'),0)} |")
    A("")

    A("## 5. 错误分析\n")
    cm2 = m2m["fit_confusion"]; cm4 = m4m["fit_confusion"]
    yes2 = cm2.get(("yes", "yes"), 0) + cm2.get(("no", "yes"), 0)
    yes4 = cm4.get(("yes", "yes"), 0) + cm4.get(("no", "yes"), 0)
    A(f"1. **Yes 偏置（最突出）**：meta 模式下 2B 把 16 道 Fit 中的 {yes2} 道答成“能”，"
      f"4B 为 {yes4} 道；Fit 负例正确率只有 {neg2[0]}/{neg2[1]} 与 {neg4[0]}/{neg4[1]}。"
      "说明给尺寸并不会自动激活比较，模型倾向于“大多能放进去”的先验。")
    A("2. **Measure 读数失败**：图像模式下模型常输出 10、1、0 等整数；即使给出"
      "“净空 34 cm / 物体 30 cm”，2B 仍可能答 10。细粒度数值读出需要工具调用或显式算式。")
    cr2 = m2i["by_bucket"]["critical"]; cr4 = m4i["by_bucket"]["critical"]
    A(f"3. **临界题最难**：4 道临界题（余量 ±2–3 cm）在 2B/4B 图像模式下分别只对 "
      f"{cr2[0]}/{cr2[1]}、{cr4[0]}/{cr4[1]}；这类题正是数据集要考的重点，也最能区分模型。")
    cq4 = m4i["by_type"]["consequence"]
    A(f"4. **4B 的物理直觉略好**：Consequence 图像模式 {cq4[0]}/{cq4[1]}，是各组里最好的。")
    A(f"5. **规模不带来稳定增益**：同为 512 px 图像模式， 2B 为 "
      f"{stats_by['qwen3vl-2b_image512']['correct']}/30、4B 为 "
      f"{stats_by['qwen3vl-4b_image']['correct']}/30，说明该任务不是"
      "“换大模型就好”，而需要尺寸感知 / 几何推理 / 工具使用。")
    A("")

    A("## 6. 逐题明细（全部 30 题）\n")
    A("| # | 题号 | 题型 | 问题 | 真值 | " + " | ".join(
        short_label(t) for t in tags) + " |")
    A("|---|---|---|---|---|" + "---|" * len(tags))
    for i, rec in enumerate((json.loads(l) for l in open(OUT / "qa_all.jsonl")), 1):
        cells = []
        for t in tags:
            p = pred_by[t].get(rec["qid"])
            if not p:
                cells.append("—")
                continue
            ps = p["pred"] if p["pred"] is not None else "—"
            cells.append(("✅" if p["correct"] else "❌") + f" `{ps}`")
        A(f"| {i} | `{rec['qid']}` | {TYPE_CN[rec['type']]} | {rec['question']} | "
          f"`{rec['answer']}` | " + " | ".join(cells) + " |")
    A("")

    A("## 7. 复现命令\n")
    A("```bash")
    A("cd /disk/chenlt/spatial/spatialfit-poc")
    A("# Qwen 环境（不要用 BlenderProc 的 env）")
    A("PY=/disk/zhangzy/venvs/spatialstack-qwen35-py310/bin/python")
    A("")
    A("CUDA_VISIBLE_DEVICES=3 $PY scripts/07_vlm_baseline.py --model qwen3vl-2b --mode image")
    A("CUDA_VISIBLE_DEVICES=3 $PY scripts/07_vlm_baseline.py --model qwen3vl-2b --mode image \\")
    A("    --max-edge 512 --out report/preds_qwen3vl-2b_image512.jsonl")
    A("CUDA_VISIBLE_DEVICES=3 $PY scripts/07_vlm_baseline.py --model qwen3vl-2b --mode meta")
    A("CUDA_VISIBLE_DEVICES=0 $PY scripts/07_vlm_baseline.py --model qwen3vl-4b --mode image --max-edge 512 --gpu-mem-gib 5")
    A("CUDA_VISIBLE_DEVICES=0 $PY scripts/07_vlm_baseline.py --model qwen3vl-4b --mode meta")
    A("")
    A("# 生成报告")
    A("/disk/chenlt/envs/spatialfit/bin/python scripts/08_vlm_report.py")
    A("```\n")

    A("## 8. 局限与下一步\n")
    A("- **样本小**：30 题只够看方向，95% CI 约 ±17–18 个百分点；结论应视为“有信号/未饱和”，"
      "而不是精确排名。")
    A("- **单次 greedy**：未做多次采样或置信区间估计；中文答案解析也只取首个数字/极性词。")
    A("- **图像不含标尺**：纯图像模式下 cm 级判断本身信息不足，低分是任务性质决定的，"
      "不代表数据有错；meta 模式用来单独考察推理。")
    A("- **下一步**：① 用 Qwen2.5-VL-7B / 更大模型复测；② 给模型尺寸后要求显式列出三向余量"
      "（chain-of-thought / 工具调用）；③ 增加 Place 题型与多视角一致性。")
    A("")

    A("## 9. 附：仓库与产物说明\n")
    A("```text")
    A("spatialfit-poc/")
    A("├── 空间适配数据集-SpatialFit.md   # idea / 数据集规格原文")
    A("├── README.md                      # 项目总览与运行指南")
    A("├── docs/QA_preview.md             # 30 题人读预览")
    A("├── spatialfit/                    # 场景构建库（几何 / 物理 / QA 生成）")
    A("├── scripts/")
    A("│   ├── 01_build_scenes.py         # BlenderProc 搭建两个场景")
    A("│   ├── 02_physics.py              # 碰撞 / 物理校验")
    A("│   ├── 03_render.py               # RGB / depth / instance / seg 渲染")
    A("│   ├── 04_make_qa.py              # 生成 30 题")
    A("│   ├── 05_evaluate.py             # 394 项自检")
    A("│   ├── 06_make_docs.py            # 生成 QA_preview")
    A("│   ├── 07_vlm_baseline.py         # Qwen3-VL 推理基线")
    A("│   ├── 08_vlm_report.py           # 生成本报告")
    A("│   └── 09_render_video.py          # VSI-Bench 风格视频（逐帧 + ffmpeg）")
    A("├── out/<scene>/                   # scene.json / objects.json / qa.jsonl / collision_report.json")
    A("│   └── render/                    # rgb_*.png · depth_*.{exr,npy} · instance_*.npy · seg_*.png · cam_*.json")
    A("└── report/                        # 本报告 + 预测 jsonl + assets/")
    A("```\n")
    A("**`seg_0000.png` 是什么**：`render/` 里的实例分割可视化图（semantic/instance segmentation）。"
      "BlenderProc 渲染时为每个物体实例分配一个唯一 ID，再用固定调色板把 ID 上色成伪彩色图，"
      "所以它是大块纯色、无光照和纹理。它与 `rgb_0000.png` 是**同一相机、同一视角**，"
      "数值真值在 `instance_0000.npy`（H×W 的整数实例 ID），`seg_0000.png` 只是它的上色版本。"
      "用途是分离物体/遮挡、生成 2D 框或掩码；**本报告的 VLM 提问用的是 `rgb_*.png`，不是 seg 图**。"
      "编号 `0000/0001/0002` 依次对应 `cam_0/1/2`（wide / container / oblique 三个视角）。\n")

    (REPORT / "VLM_BASELINE.md").write_text("\n".join(L), encoding="utf-8")
    print(f"[md] {REPORT/'VLM_BASELINE.md'} ({len(L)} lines)")

    # ------------------------------------------------------------ HTML
    def esc(s):
        return html.escape(str(s))

    def img_tag(path, alt="", cls="shot"):
        mime = "image/png" if str(path).endswith(".png") else "image/jpeg"
        return f'<img class="{cls}" alt="{esc(alt)}" src="{b64(path, mime)}">'

    H = []
    Q = H.append
    Q("<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>")
    Q("<meta name='viewport' content='width=device-width,initial-scale=1'>")
    Q("<title>SpatialFit · Qwen3-VL 基线报告</title><style>")
    Q("""
    :root{--ink:#182026;--mut:#5f6b76;--line:#e3e7ea;--bg:#f6f7f8;--card:#fff;
          --accent:#1f6feb;--ok:#1a7f37;--bad:#c62828;}
    *{box-sizing:border-box}
    body{margin:0;background:var(--bg);color:var(--ink);
         font:15px/1.65 -apple-system,"Segoe UI","Noto Sans CJK SC","PingFang SC",sans-serif}
    .wrap{max-width:1100px;margin:0 auto;padding:32px 22px 80px}
    h1{font-size:30px;margin:6px 0 4px}
    h2{font-size:22px;margin:44px 0 12px;padding-bottom:8px;border-bottom:2px solid var(--line)}
    h3{font-size:17px;margin:26px 0 10px}
    .sub{color:var(--mut);margin-bottom:24px}
    .hero{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:22px 0 8px}
    .kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}
    .kpi .v{font-size:26px;font-weight:700}
    .kpi .k{color:var(--mut);font-size:12.5px;margin-top:2px}
    .kpi .c{color:var(--mut);font-size:11.5px}
    .card{background:var(--card);border:1px solid var(--line);border-radius:12px;
          padding:18px 20px;margin:16px 0}
    .shot{width:100%;border-radius:10px;border:1px solid var(--line);display:block}
    .shot.small{max-width:760px}
    table{border-collapse:collapse;width:100%;background:var(--card);
          font-size:13.5px;margin:10px 0 4px;border-radius:10px;overflow:hidden}
    th,td{border-bottom:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top}
    th{background:#f0f2f4;font-weight:600}
    tr:last-child td{border-bottom:0}
    code{background:#eef1f3;border-radius:5px;padding:1px 5px;font-size:12.5px}
    pre{background:#11161c;color:#e6edf3;padding:14px 16px;border-radius:10px;
        overflow:auto;font-size:12.5px;line-height:1.55}
    .ok{color:var(--ok);font-weight:600}
    .bad{color:var(--bad);font-weight:600}
    .note{background:#fff8e6;border:1px solid #f0dfa8;border-radius:10px;padding:12px 16px}
    .grid2{display:grid;grid-template-columns:1fr 1fr;gap:18px}
    @media(max-width:760px){.hero{grid-template-columns:repeat(2,1fr)}.grid2{grid-template-columns:1fr}}
    """)
    Q("</style></head><body><div class='wrap'>")
    Q("<h1>SpatialFit · Qwen3-VL 基线报告</h1>")
    Q("<div class='sub'>零样本图像基线 + 尺寸提示消融 · 2 场景 × 15 题 = 30 题 · 本机 Qwen3-VL 2B / 4B · "
      "2026-12-01 · 由 <code>scripts/08_vlm_report.py</code> 自动生成</div>")

    # KPI cards
    Q("<div class='hero'>")
    for t in tags:
        st = stats_by[t]
        lo, hi = st["ci"]
        Q(f"<div class='kpi'><div class='v'>{st['acc']*100:.1f}%</div>"
          f"<div class='k'>{esc(RUN_LABEL[t][0])} · {esc(RUN_LABEL[t][1])}</div>"
          f"<div class='c'>{st['correct']}/{st['n']} · 95% CI {lo*100:.0f}–{hi*100:.0f}%</div></div>")
    Q("</div>")

    Q(f"<div class='card note'><b>一句话结论：</b>{len(tags)} 组设置 "
      f"{min(accs)*100:.1f}%–{max(accs)*100:.1f}%，远未饱和，"
      "任务对现成 VLM 有信号；Measure 与临界 Fit 是主要失分点。"
      "meta 模式下模型对 Fit 几乎全答“能”，说明它没有真正执行余量规则。</div>")

    Q("<h2>1. 实验设置</h2><div class='card'>")
    Q("<table><tr><th>项</th><th>设置</th></tr>"
      "<tr><td>模型</td><td>Qwen3-VL-2B-Instruct / Qwen3-VL-4B-Instruct（本机权重）</td></tr>"
      "<tr><td>精度 / 解码</td><td>bfloat16 · greedy · max_new_tokens=16</td></tr>"
      "<tr><td>图像模式</td><td>3 视角；2B 跑 768 / 512 两档，4B 仅 512（显存受限），"
      "<b>2B-512 为同分辨率控制组</b></td></tr>"
      "<tr><td>尺寸模式</td><td>container 视角 + 物体/层净空尺寸文本（Fit/Measure）</td></tr>"
      "<tr><td>硬件</td><td>RTX 4090 ×4（共享；4B 图像模式曾用 5 GiB 显存 + CPU offload）</td></tr>"
      "</table></div>")

    Q("<h2>2. 场景可视化</h2>")
    Q("<h3>场景 A · 厨房橱柜（28 / 34 / 40 cm）</h3>")
    Q(img_tag(ASSETS/"scene_kitchen_views.jpg", "厨房三视角"))
    Q("<div class='card'>" + img_tag(ASSETS/"spec_kitchen.png", "厨房规格", "shot small") + "</div>")
    Q("<p>外廓 80×40×115 cm，净开口宽 76 cm、净深 38 cm；含双开门与墙面插座，"
      "用于 door-swing / outlet 两类后果题。</p>")
    Q("<h3>场景 B · 仓储货架（32 / 45 cm，开口 100 cm）</h3>")
    Q(img_tag(ASSETS/"scene_warehouse_views.jpg", "货架三视角"))
    Q("<div class='card'>" + img_tag(ASSETS/"spec_warehouse.png", "货架规格", "shot small") + "</div>")
    Q("<p>外廓 120×60×150 cm，净开口宽 100 cm、净深 60 cm；底层离地 12 cm 作为叉车入叉净空。</p>")
    if videos:
        Q("<h3>视频漫游 demo · VSI-Bench 风格（<code>scripts/09_render_video.py</code>）</h3>")
        Q("<div class='grid2'>")
        for sid, cap in (("kitchen_001", "场景 A · 厨房橱柜"),
                         ("warehouse_001", "场景 B · 仓储货架")):
            if sid not in videos:
                continue
            Q(f"<figure style='margin:0'><video class='shot' controls muted loop playsinline "
              f"preload='metadata' src='{b64_video(videos[sid])}'></video>"
              f"<figcaption style='color:var(--mut);font-size:12.5px;margin-top:6px'>"
              f"{cap} · {video_desc[sid]}</figcaption></figure>")
        Q("</div>")
        Q("<p>相机沿 5 个关键帧做 Catmull-Rom 平滑推进，逐帧渲染 RGB 后用 ffmpeg 编码 H.264；"
          "每帧内参 <code>K</code> 与外参 <code>cam2world</code> 写入 "
          "<code>out/&lt;scene&gt;/video/cameras.jsonl</code>。"
          "该 demo 仅验证视频链路；真正对齐 VSI-Bench 还需要 30–60 s 的多房间轨迹与视频级 QA。</p>")

    Q("<h2>3. 示例问题</h2>")
    for i, ex in enumerate(EXAMPLES, 1):
        rec = qa[ex["qid"]]
        n_ok = sum(1 for t in tags
                   if pred_by[t].get(rec["qid"], {}).get("correct"))
        Q(f"<div class='card'><h3>示例 {i} · <code>{esc(rec['qid'])}</code> · "
          f"{esc(ex['tag'])} · 本次答对 {n_ok}/{len(tags)}</h3>")
        Q(img_tag(ex_assets[rec["qid"]], rec["qid"], "shot small"))
        Q(f"<p><b>问题：</b>{esc(rec['question'])}<br>"
          f"<b>真值：</b><code>{esc(rec['answer'])}</code>（{esc(rec['answer_text'])}）</p>")
        Q(f"<p><b>依据：</b>{esc(ex['why'])}</p>")
        Q("<table><tr><th>模型</th><th>输入</th><th>预测</th><th>结果</th></tr>")
        for t in tags:
            p = pred_by[t].get(rec["qid"])
            if not p:
                continue
            ps = p["pred"] if p["pred"] is not None else "—"
            cls = "ok" if p["correct"] else "bad"
            txt = "✅ 正确" if p["correct"] else "❌ 错误"
            Q(f"<tr><td>{esc(RUN_LABEL[t][0])}</td><td>{esc(RUN_LABEL[t][1])}</td>"
              f"<td><code>{esc(ps)}</code></td><td class='{cls}'>{txt}</td></tr>")
        Q("</table></div>")

    Q("<h2>4. 结果总表</h2>")
    Q("<table><tr><th>设置</th><th>总准确率</th><th>95% CI</th><th>Fit</th>"
      "<th>Measure</th><th>Consequence</th></tr>")
    for t in tags:
        st = stats_by[t]
        lo, hi = st["ci"]
        bt = st["by_type"]
        Q(f"<tr><td>{esc(RUN_LABEL[t][0])} · {esc(RUN_LABEL[t][1])}</td>"
          f"<td><b>{st['acc']*100:.1f}%</b> ({st['correct']}/{st['n']})</td>"
          f"<td>{lo*100:.0f}–{hi*100:.0f}%</td>"
          f"<td>{bt.get('fit',[0,0])[0]}/{bt.get('fit',[0,0])[1]}</td>"
          f"<td>{bt.get('measure',[0,0])[0]}/{bt.get('measure',[0,0])[1]}</td>"
          f"<td>{bt.get('consequence',[0,0])[0]}/{bt.get('consequence',[0,0])[1]}</td></tr>")
    Q("</table>")

    Q("<div class='grid2'>")
    Q("<div><h3>按场景</h3><table><tr><th>运行</th><th>厨房</th><th>货架</th></tr>")
    for t in tags:
        st = stats_by[t]
        k = st["by_scene"].get("kitchen_001", [0, 0])
        w = st["by_scene"].get("warehouse_001", [0, 0])
        Q(f"<tr><td>{esc(RUN_LABEL[t][0])} · {esc(RUN_LABEL[t][1])}</td>"
          f"<td>{k[0]}/{k[1]}</td><td>{w[0]}/{w[1]}</td></tr>")
    Q("</table></div>")
    Q("<div><h3>Fit 分桶</h3><table><tr><th>运行</th><th>正例</th><th>负例</th><th>临界</th></tr>")
    for t in tags:
        b = stats_by[t]["by_bucket"]
        Q(f"<tr><td>{esc(RUN_LABEL[t][0])} · {esc(RUN_LABEL[t][1])}</td>"
          f"<td>{b.get('positive',[0,0])[0]}/{b.get('positive',[0,0])[1]}</td>"
          f"<td>{b.get('negative',[0,0])[0]}/{b.get('negative',[0,0])[1]}</td>"
          f"<td>{b.get('critical',[0,0])[0]}/{b.get('critical',[0,0])[1]}</td></tr>")
    Q("</table></div></div>")

    Q("<h3>Fit 混淆矩阵（行=真值，列=预测）</h3>")
    Q("<table><tr><th>运行</th><th>真能→答能</th><th>真能→答不能</th>"
      "<th>真不能→答能</th><th>真不能→答不能</th></tr>")
    for t in tags:
        cm = stats_by[t]["fit_confusion"]
        Q(f"<tr><td>{esc(RUN_LABEL[t][0])} · {esc(RUN_LABEL[t][1])}</td>"
          f"<td>{cm.get(('yes','yes'),0)}</td><td>{cm.get(('yes','no'),0)}</td>"
          f"<td>{cm.get(('no','yes'),0)}</td><td>{cm.get(('no','no'),0)}</td></tr>")
    Q("</table>")

    Q("<h2>5. 错误分析</h2><div class='card'><ol>")
    Q(f"<li><b>Yes 偏置：</b>meta 模式下 2B 把 16 道 Fit 中的 {yes2} 道答成“能”，"
      f"4B 为 {yes4} 道；负例正确率 {neg2[0]}/{neg2[1]} 与 {neg4[0]}/{neg4[1]}。"
      "模型没有执行“任一余量 ≤ −1 cm 则不能”的规则。</li>")
    Q("<li><b>Measure 读数失败：</b>图像模式常输出 10/1/0；即使给出 34 vs 30 cm，"
      "2B 仍可能答 10。细粒度数值读出需要工具或显式算式。</li>")
    Q(f"<li><b>临界题最难：</b>4 道临界题在 2B/4B 图像模式分别只对 "
      f"{cr2[0]}/{cr2[1]}、{cr4[0]}/{cr4[1]}。</li>")
    Q(f"<li><b>4B 物理直觉略好：</b>Consequence 图像模式 {cq4[0]}/{cq4[1]} 为各组最佳。</li>")
    Q(f"<li><b>规模不带来稳定增益：</b>同 512 px 图像模式 2B "
      f"{stats_by['qwen3vl-2b_image512']['correct']}/30 vs 4B "
      f"{stats_by['qwen3vl-4b_image']['correct']}/30。</li>")
    Q("</ol></div>")

    Q("<h2>6. 逐题明细</h2>")
    Q("<table><tr><th>#</th><th>题号</th><th>题型</th><th>问题</th><th>真值</th>")
    for t in tags:
        Q(f"<th>{esc(short_label(t))}</th>")
    Q("</tr>")
    for i, rec in enumerate((json.loads(l) for l in open(OUT / "qa_all.jsonl")), 1):
        Q(f"<tr><td>{i}</td><td><code>{esc(rec['qid'])}</code></td>"
          f"<td>{TYPE_CN[rec['type']]}</td><td>{esc(rec['question'])}</td>"
          f"<td><code>{esc(rec['answer'])}</code></td>")
        for t in tags:
            p = pred_by[t].get(rec["qid"])
            if not p:
                Q("<td>—</td>")
                continue
            ps = p["pred"] if p["pred"] is not None else "—"
            cls = "ok" if p["correct"] else "bad"
            mark = "✅" if p["correct"] else "❌"
            Q(f"<td class='{cls}'>{mark} <code>{esc(ps)}</code></td>")
        Q("</tr>")
    Q("</table>")

    Q("<h2>7. 复现</h2><pre>cd /disk/chenlt/spatial/spatialfit-poc\n"
      "PY=/disk/zhangzy/venvs/spatialstack-qwen35-py310/bin/python\n\n"
      "CUDA_VISIBLE_DEVICES=3 $PY scripts/07_vlm_baseline.py --model qwen3vl-2b --mode image\n"
      "CUDA_VISIBLE_DEVICES=3 $PY scripts/07_vlm_baseline.py --model qwen3vl-2b --mode image "
      "--max-edge 512 --out report/preds_qwen3vl-2b_image512.jsonl\n"
      "CUDA_VISIBLE_DEVICES=3 $PY scripts/07_vlm_baseline.py --model qwen3vl-2b --mode meta\n"
      "CUDA_VISIBLE_DEVICES=0 $PY scripts/07_vlm_baseline.py --model qwen3vl-4b --mode image --max-edge 512 --gpu-mem-gib 5\n"
      "CUDA_VISIBLE_DEVICES=0 $PY scripts/07_vlm_baseline.py --model qwen3vl-4b --mode meta\n\n"
      "/disk/chenlt/envs/spatialfit/bin/python scripts/08_vlm_report.py</pre>")

    Q("<h2>8. 局限</h2><div class='card'><ul>"
      "<li>30 题样本小，95% CI 约 ±17–18 个百分点，结论应视为“有信号/未饱和”。</li>"
      "<li>单次 greedy，未做多次采样；中文答案解析只取首个数字/极性词。</li>"
      "<li>纯图像不含标尺，cm 级判断信息不足；meta 模式用于单独考察推理。</li>"
      "<li>下一步：更大模型、显式列余量/工具调用、增加 Place 题型与多视角一致性。</li>"
      "</ul></div>")

    Q("<h2>9. 附：仓库与产物说明</h2><div class='card'>")
    Q("<p><b>`seg_0000.png` 是什么：</b>它是 <code>render/</code> 下的<b>实例分割可视化图</b>。"
      "渲染时为每个物体实例分配唯一 ID，再用固定调色板上色成伪彩色图，所以是大块纯色、"
      "无光照纹理；它与 <code>rgb_0000.png</code> <b>同一相机同一视角</b>，"
      "真值在 <code>instance_0000.npy</code>（整数实例 ID），seg 只是它的上色版。"
      "用途是物体/遮挡分离、2D 框/掩码；<b>本报告 VLM 提问用的是 rgb 图，不是 seg 图</b>。"
      "编号 0000/0001/0002 对应 cam_0/1/2（wide / container / oblique）。</p>")
    Q("<pre>spatialfit-poc/\n"
      "├── 空间适配数据集-SpatialFit.md   # idea / 规格原文\n"
      "├── README.md                      # 总览与运行指南\n"
      "├── docs/QA_preview.md             # 30 题预览\n"
      "├── spatialfit/                    # 场景构建库\n"
      "├── scripts/01_build_scenes.py … 09_render_video.py\n"
      "├── out/&lt;scene&gt;/                   # scene/objects/qa/collision + render/\n"
      "└── report/                        # 本报告 + 预测 jsonl + assets/</pre></div>")

    Q("</div></body></html>")
    (REPORT / "VLM_BASELINE.html").write_text("\n".join(H), encoding="utf-8")
    print(f"[html] {REPORT/'VLM_BASELINE.html'} ({len(H)} lines)")
    print(f"[json] {REPORT/'vlm_summary.json'}")
    print("[ok] assets ->", ", ".join(p.name for p in sorted(ASSETS.iterdir())))


if __name__ == "__main__":
    main()
