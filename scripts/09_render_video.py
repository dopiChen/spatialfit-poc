#!/usr/bin/env python
import blenderproc as bproc
"""Step 9: render a VSI-Bench-style walkthrough video from an existing scene.

Reuses the exact geometry/lighting builders from 03_render.py (imported as a
module), but instead of 3 fixed views it samples a smooth camera trajectory,
renders N frames, writes per-frame camera intrinsics/extrinsics, and encodes an
mp4 with ffmpeg.

Run via blenderproc (same rule as 03):
  SPATIALFIT_SCENE=out/kitchen_001 \
  /disk/chenlt/envs/spatialfit/bin/blenderproc run scripts/09_render_video.py \
      --blender-install-path /disk/chenlt/blender

Env knobs:
  VIDEO_FRAMES=72   VIDEO_FPS=12   VIDEO_W=960  VIDEO_H=720   VIDEO_SAMPLES=32
  VIDEO_DEPTH=1     (also dump per-frame depth .npy, ~2 MB/frame)
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# import 03_render.py as a module (filename starts with a digit -> spec loader)
_spec = importlib.util.spec_from_file_location("sfit_render03", ROOT / "scripts" / "03_render.py")
r3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r3)

CM = r3.CM

# camera trajectory keyframes (position_cm, target_cm) -- a person walking in
TRAJECTORIES = {
    "kitchen_001": [
        ([120, 470, 165], [90, 30, 75]),
        ([110, 360, 150], [60, 30, 72]),
        ([80, 280, 130], [30, 28, 68]),
        ([40, 210, 115], [5, 25, 62]),
        ([10, 150, 100], [-5, 25, 58]),
    ],
    "warehouse_001": [
        ([60, 480, 250], [0, 60, 80]),
        ([50, 380, 220], [0, 50, 75]),
        ([30, 290, 180], [0, 40, 70]),
        ([10, 220, 140], [0, 30, 60]),
        ([0, 170, 110], [0, 20, 55]),
    ],
}


def catmull_rom(pts, t):
    """Uniform Catmull-Rom through control points; t in [0,1]."""
    p = np.asarray(pts, dtype=np.float64)
    n = len(p) - 1
    x = min(max(t, 0.0), 1.0) * n
    i = min(int(x), n - 1)
    u = x - i
    p0 = p[max(i - 1, 0)]
    p1 = p[i]
    p2 = p[i + 1]
    p3 = p[min(i + 2, n)]
    return 0.5 * ((2 * p1) + (-p0 + p2) * u
                  + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u
                  + (-p0 + 3 * p1 - 3 * p2 + p3) * u ** 3)


def smoothstep(t):
    return t * t * (3 - 2 * t)


def main():
    rel = os.environ.get("SPATIALFIT_SCENE", "out/kitchen_001")
    scene_dir = Path(rel) if os.path.isabs(rel) else ROOT / rel
    scene = json.load(open(scene_dir / "scene.json", encoding="utf-8"))
    objects = json.load(open(scene_dir / "objects.json", encoding="utf-8"))

    n_frames = int(os.environ.get("VIDEO_FRAMES", 72))
    fps = float(os.environ.get("VIDEO_FPS", 12))
    width = int(os.environ.get("VIDEO_W", 960))
    height = int(os.environ.get("VIDEO_H", 720))
    samples = int(os.environ.get("VIDEO_SAMPLES", 32))
    with_depth = os.environ.get("VIDEO_DEPTH", "0") == "1"

    keys = TRAJECTORIES[scene["scene_id"]]
    lens = scene["cameras"][0]["lens_mm"]

    bproc.init()
    for ob in list(bpy.data.objects):
        if ob.type in {"MESH", "LIGHT"}:
            bpy.data.objects.remove(ob, do_unlink=True)

    bproc.renderer.set_max_amount_of_samples(samples)
    bproc.renderer.set_noise_threshold(0.01)
    try:
        bproc.renderer.set_denoiser("OPTIX")
    except Exception:
        bproc.renderer.set_denoiser("OPENIMAGEDENOISE")
    bproc.renderer.set_output_format("PNG", color_depth=8)

    r3.build_room(scene)
    r3.build_container(scene)
    r3.build_objects(objects)
    r3.verify_object_poses(objects)
    r3.add_lights(scene)

    bproc.camera.set_intrinsics_from_blender_params(
        lens=lens, lens_unit="MILLIMETERS", image_width=width, image_height=height)
    K = np.array(bproc.camera.get_intrinsics_as_K_matrix())

    out_root = scene_dir / "video"
    frames_dir = out_root / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True)
    scratch = out_root / "_scratch"
    scratch.mkdir(exist_ok=True)

    if with_depth:
        bproc.renderer.enable_depth_output(activate_antialiasing=False,
                                           output_dir=str(scratch), file_prefix="depth_")

    cam_records = []
    t_start = time.time()
    for i in range(n_frames):
        t = smoothstep(i / max(1, n_frames - 1))
        pos = catmull_rom([k[0] for k in keys], t)
        tgt = catmull_rom([k[1] for k in keys], t)
        mat = r3.camera_matrix(list(pos), list(tgt))
        bproc.camera.add_camera_pose(mat, frame=0)

        data = bproc.renderer.render(output_dir=str(scratch), file_prefix="f_")
        rgb = np.asarray(data["colors"][0])[:, :, :3]
        Image.fromarray(rgb).save(frames_dir / f"frame_{i:04d}.png")
        if with_depth:
            depth = np.asarray(data["depth"][0], dtype=np.float32)
            np.save(frames_dir / f"depth_{i:04d}.npy", depth)

        cam_records.append({
            "frame": i, "t_s": round(i / fps, 4),
            "position_cm": [round(float(v), 2) for v in pos],
            "target_cm": [round(float(v), 2) for v in tgt],
            "lens_mm": lens, "width": width, "height": height,
            "K": K.tolist(),
            "cam2world": np.asarray(mat).tolist(),
            "rgb": f"frames/frame_{i:04d}.png",
        })
        if i % 12 == 0 or i == n_frames - 1:
            print(f"[09] frame {i + 1}/{n_frames} ({time.time() - t_start:.1f}s)", flush=True)

    with open(out_root / "cameras.jsonl", "w", encoding="utf-8") as f:
        for r in cam_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    meta = {
        "scene_id": scene["scene_id"], "fps": fps, "n_frames": n_frames,
        "duration_s": round(n_frames / fps, 2), "width": width, "height": height,
        "samples": samples, "lens_mm": lens, "with_depth": with_depth,
        "frames": "frames/frame_%04d.png", "cameras": "cameras.jsonl",
    }
    json.dump(meta, open(out_root / "meta.json", "w"), ensure_ascii=False, indent=2)

    mp4 = out_root / f"{scene['scene_id']}_walkthrough.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-framerate", str(fps), "-i", str(frames_dir / "frame_%04d.png"),
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
           "-movflags", "+faststart", str(mp4)]
    subprocess.run(cmd, check=True)

    dt = time.time() - t_start
    print(f"[09] {n_frames} frames in {dt:.0f}s ({dt / n_frames:.2f}s/frame) -> {mp4}")
    print(f"[09] video {meta['duration_s']}s @ {fps}fps, {width}x{height}; cameras -> {out_root/'cameras.jsonl'}")


if __name__ == "__main__":
    main()
