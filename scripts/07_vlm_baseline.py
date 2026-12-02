#!/usr/bin/env python
"""Step 7: zero-shot VLM baseline on the 30 SpatialFit questions.

Runs a local Qwen3-VL checkpoint (2B/4B/8B) over out/qa_all.jsonl and stores
per-question predictions so the report generator can compute accuracy.

Two prompt modes:
  image : the model only sees the rendered views + the Chinese question
  meta  : the model additionally gets the object / shelf dimensions
          (an ``oracle metadata`` ablation that isolates reasoning from perception)

Run with the Qwen venv (NOT the BlenderProc env):
  CUDA_VISIBLE_DEVICES=0 \
  /disk/zhangzy/venvs/spatialstack-qwen35-py310/bin/python \
      scripts/07_vlm_baseline.py --model qwen3vl-2b --mode image
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from pathlib import Path

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import torch
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"

MODELS = {
    "qwen3vl-2b": "/disk/guozh/huggingface/Qwen3-VL-2B-Instruct",
    "qwen3vl-4b": "/disk/zhangzy/models/Qwen3-VL-4B-Instruct",
    "qwen3vl-8b": "/disk/zhangzy/models/Qwen3-VL-8B-Instruct",
}

# ---------------------------------------------------------------- text helpers
NEG = ["不能", "不可以", "不行", "不会", "放不下", "装不下", "否", "no", "No", "NO"]
POS = ["能", "可以", "行", "会", "是", "放得下", "装得下", "yes", "Yes", "YES"]


def parse_yesno(text: str):
    t = text.strip()
    for w in NEG:
        if w in t:
            return "no"
    for w in POS:
        if w in t:
            return "yes"
    return "?"


CN = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
      "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def parse_number(text: str):
    m = re.search(r"-?\d+(?:\.\d+)?", text)
    if m:
        return float(m.group())
    # simple Chinese numerals (up to 99)
    t = text.strip()
    m = re.search(r"([一二两三四五六七八九十]+)", t)
    if not m:
        return None
    s = m.group(1)
    if "十" in s:
        a, _, b = s.partition("十")
        tens = CN.get(a, 1) if a else 1
        ones = CN.get(b, 0) if b else 0
        return float(tens * 10 + ones)
    return float(CN.get(s, 0))


# ---------------------------------------------------------------- prompts
def object_meta(scene_id: str):
    objs = json.load(open(OUT / scene_id / "objects.json"))
    return {o["obj_id"]: o for o in objs}


def level_meta(scene_id: str):
    sc = json.load(open(OUT / scene_id / "scene.json"))
    return {int(l["index"]): l for l in sc["container"]["levels"]}, sc["container"]


def build_prompt(rec: dict, mode: str) -> str:
    q = rec["question"]
    t = rec["type"]
    if t == "fit":
        if mode == "image":
            return (f"你是一个空间推理助手。请观察图片，判断下面的物体能否放进指定层。\n"
                    f"问题：{q}\n只回答“能”或“不能”，不要解释。")
        obj = object_meta(rec["scene_id"])[rec["params"]["object"]]
        lv = level_meta(rec["scene_id"])[0][rec["params"]["level"]]
        w, d, h = obj["size_cm"]
        cw, cd, ch = lv["clear_width_cm"], lv["clear_depth_cm"], lv["clear_height_cm"]
        return (f"已知尺寸（单位 cm）：\n"
                f"- 物体「{obj['label']}」宽×深×高 = {w:g}×{d:g}×{h:g}\n"
                f"- 第{lv['index']}层净空 宽×深×高 = {cw:g}×{cd:g}×{ch:g}\n"
                f"判定规则：任一方向余量 ≤ -1 cm 则不能；所有方向余量 ≥ +1 cm 则能。\n"
                f"问题：{q}\n只回答“能”或“不能”，不要解释。")
    if t == "measure":
        if mode == "image":
            return (f"你是一个空间推理助手。请观察图片并回答下面的测量问题。\n"
                    f"问题：{q}\n只回答一个数字（单位厘米），不要解释。")
        ev = rec["evidence"]
        return (f"已知：净空尺寸 = {ev['clearance_cm']:g} cm，物体对应尺寸 = "
                f"{ev['object_cm']:g} cm。\n问题：{q}\n"
                f"只回答一个数字（单位厘米），不要解释。")
    # consequence
    wants_hui = ("会" in q) and ("能" not in q)
    tokens = "“会”或“不会”" if wants_hui else "“能”或“不能”"
    return (f"你是一个空间推理助手。请观察图片并回答下面的后果问题。\n"
            f"问题：{q}\n只回答{tokens}，不要解释。")


def images_for(rec: dict, mode: str, max_edge: int):
    paths = [OUT / rec["scene_id"] / p for p in rec["images"]]
    if mode == "meta" and rec["type"] in ("fit", "measure"):
        paths = [paths[1]]  # container view only
    imgs = []
    for p in paths:
        im = Image.open(p).convert("RGB")
        if max(im.size) > max_edge:
            s = max_edge / max(im.size)
            im = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))),
                           Image.LANCZOS)
        imgs.append(im)
    return imgs


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3vl-2b", choices=list(MODELS))
    ap.add_argument("--mode", default="image", choices=["image", "meta"])
    ap.add_argument("--max-edge", type=int, default=768)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--gpu-mem-gib", type=float, default=0.0,
                    help="If >0, use device_map=auto with this GPU budget and CPU offload")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    tag = f"{args.model}_{args.mode}"
    out_path = Path(args.out) if args.out else (ROOT / "report" / f"preds_{tag}.jsonl")
    out_path = out_path.expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    recs = [json.loads(l) for l in open(OUT / "qa_all.jsonl")]
    if args.limit:
        recs = recs[: args.limit]

    from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

    path = MODELS[args.model]
    print(f"[load] {args.model} <- {path}", flush=True)
    t0 = time.time()
    proc = AutoProcessor.from_pretrained(path, trust_remote_code=True)
    if args.gpu_mem_gib > 0:
        dm = "auto"
        mm = {0: f"{args.gpu_mem_gib}GiB", "cpu": "64GiB"}
        print(f"[load] device_map=auto max_memory={mm}", flush=True)
        model = Qwen3VLForConditionalGeneration.from_pretrained(
            path, dtype=torch.bfloat16, device_map=dm, max_memory=mm,
            attn_implementation="sdpa").eval()
    else:
        model = Qwen3VLForConditionalGeneration.from_pretrained(
            path, dtype=torch.bfloat16, device_map={"": "cuda:0"},
            attn_implementation="sdpa").eval()
    tok = proc.tokenizer
    print(f"[load] done in {time.time()-t0:.1f}s", flush=True)

    rows = []
    t_start = time.time()
    correct = 0
    for i, rec in enumerate(recs, 1):
        prompt = build_prompt(rec, args.mode)
        imgs = images_for(rec, args.mode, args.max_edge)
        msgs = [{"role": "user", "content": [
            *[{"type": "image", "image": "x"} for _ in imgs],
            {"type": "text", "text": prompt}]}]
        text = proc.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        inp = proc(text=[text], images=imgs, return_tensors="pt", padding=True)
        inp = {k: (v.to("cuda:0") if torch.is_tensor(v) else v) for k, v in inp.items()}

        t1 = time.time()
        with torch.inference_mode():
            gen = model.generate(**inp, max_new_tokens=16, do_sample=False,
                                 pad_token_id=tok.pad_token_id)
        raw = tok.decode(gen[0, inp["input_ids"].shape[1]:], skip_special_tokens=True)
        dt = time.time() - t1

        if rec["type"] == "measure":
            pred = parse_number(raw)
            gt = float(rec["answer"])
            ok = pred is not None and abs(pred - gt) < 1e-6
            pred_s = None if pred is None else (int(pred) if pred == int(pred) else pred)
        else:
            pred = parse_yesno(raw)
            gt = rec["answer"]
            ok = pred == gt
            pred_s = pred

        correct += int(ok)
        rows.append({
            "qid": rec["qid"], "scene_id": rec["scene_id"], "type": rec["type"],
            "bucket": rec.get("bucket"), "question": rec["question"],
            "gt": rec["answer"], "pred": pred_s, "raw": raw.strip(),
            "correct": bool(ok), "latency_s": round(dt, 2),
            "n_images": len(imgs),
        })
        flag = "OK " if ok else "MISS"
        print(f"[{i:02d}/{len(recs)}] {flag} {rec['qid']:12s} gt={rec['answer']:>3s} "
              f"pred={str(pred_s):>4s} raw={raw.strip()[:40]!r} ({dt:.1f}s)", flush=True)

    total = time.time() - t_start
    with open(out_path, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    summary = {
        "model": args.model, "model_path": path, "mode": args.mode,
        "max_edge": args.max_edge, "n": len(rows),
        "correct": correct, "accuracy": round(correct / max(1, len(rows)), 4),
        "total_s": round(total, 1),
        "preds": str(out_path.relative_to(ROOT)),
    }
    sum_path = out_path.with_suffix(".summary.json")
    json.dump(summary, open(sum_path, "w"), ensure_ascii=False, indent=2)
    print(f"[done] {correct}/{len(rows)} = {summary['accuracy']*100:.1f}% "
          f"in {total:.0f}s -> {out_path}", flush=True)


if __name__ == "__main__":
    main()
