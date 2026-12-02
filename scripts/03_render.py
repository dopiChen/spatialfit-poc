import blenderproc as bproc

# Step 3: BlenderProc render (RGB + depth EXR + instance mask + camera params).
#
# Run via:
#     SPATIALFIT_SCENE=out/kitchen_001 blenderproc run scripts/03_render.py
#
# The scene is rebuilt from scene.json (panels) and objects.json (parts) in
# metres, i.e. the exact same numbers PyBullet uses, only unit-converted.

import json
import math
import os
import sys
import time

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

CM = 0.01
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CATEGORY_STRUCTURE = 1
CATEGORY_OBJECT = 2
TARGET_OBJECTS = set()

MATERIALS = {
    "wood":       dict(color=(0.560, 0.400, 0.255), rough=0.42, metal=0.0),
    "wood_dark":  dict(color=(0.290, 0.195, 0.125), rough=0.50, metal=0.0),
    "wood_light": dict(color=(0.700, 0.545, 0.375), rough=0.38, metal=0.0),
    "stone":      dict(color=(0.840, 0.840, 0.820), rough=0.22, metal=0.0),
    "steel":      dict(color=(0.330, 0.380, 0.440), rough=0.38, metal=0.65),
    "deck":       dict(color=(0.520, 0.545, 0.560), rough=0.48, metal=0.45),
    "wall":       dict(color=(0.860, 0.845, 0.810), rough=0.85, metal=0.0),
    "floor":      dict(color=(0.430, 0.430, 0.415), rough=0.75, metal=0.0),
    "marking":    dict(color=(0.850, 0.640, 0.060), rough=0.70, metal=0.0),
}

_mat_cache = {}


def get_mat(key, color=None, bump=0.0):
    ck = key if color is None else key + "_" + "_".join(f"{c:.2f}" for c in color)
    if ck in _mat_cache:
        return _mat_cache[ck]
    spec = MATERIALS.get(key, dict(color=(0.6, 0.6, 0.6), rough=0.5, metal=0.0))
    col = color if color is not None else spec["color"]
    mat = bpy.data.materials.new(ck)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (float(col[0]), float(col[1]), float(col[2]), 1.0)
    bsdf.inputs["Roughness"].default_value = float(spec["rough"])
    bsdf.inputs["Metallic"].default_value = float(spec["metal"])
    _mat_cache[ck] = mat
    return mat


def _part_color(base, kind):
    if kind == "body":
        return base
    if kind == "accent":
        return [max(0.0, c * 0.55) for c in base]
    if kind == "dark":
        return [0.05, 0.05, 0.055]
    return base


def new_part(name, part, mat):
    bm = bmesh.new()
    if part["type"] == "box":
        w, d, h = part["size"]
        verts = bmesh.ops.create_cube(bm, size=1.0)["verts"]
        bmesh.ops.scale(bm, vec=(w * CM, d * CM, h * CM), verts=verts, space=Matrix.Identity(4))
    else:
        r = part["d"] * CM / 2.0
        verts = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=48,
                                      radius1=r, radius2=r, depth=part["h"] * CM)["verts"]
    off = part["offset"]
    bmesh.ops.translate(bm, vec=(off[0] * CM, off[1] * CM, off[2] * CM), verts=verts)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if part["type"] == "cyl":
        for poly in me.polygons:
            poly.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    ob.data.materials.append(mat)
    return ob


def _parts_bbox_center(parts):
    """Bbox centre of the parts in object-local space (cm).

    Catalog ``parts`` offsets are measured from the object's bottom, so the
    local origin sits at the bottom face, while ``pose.center_cm`` is the bbox
    centre.  The renderer must subtract this offset or every object floats by
    half its height.
    """
    lo = [1e9, 1e9, 1e9]
    hi = [-1e9, -1e9, -1e9]
    for p in parts:
        if p["type"] == "box":
            sx, sy, sz = p["size"]
        else:
            sx, sy, sz = p["d"], p["d"], p["h"]
        for i, s in enumerate((sx, sy, sz)):
            lo[i] = min(lo[i], p["offset"][i] - s / 2.0)
            hi[i] = max(hi[i], p["offset"][i] + s / 2.0)
    return [(lo[i] + hi[i]) / 2.0 for i in range(3)]


def make_object(name, parts, base_color, location_cm, rot_rpy_deg=(0, 0, 0), bevel=True):
    objs = []
    for i, part in enumerate(parts):
        mat = get_mat("wood", _part_color(base_color, part.get("mat", "body")))
        objs.append(new_part(f"{name}_p{i}", part, mat))
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.name = name
    ob["category_id"] = CATEGORY_OBJECT if name in TARGET_OBJECTS else CATEGORY_STRUCTURE
    lc = _parts_bbox_center(parts)
    ob.location = ((location_cm[0] - lc[0]) * CM,
                   (location_cm[1] - lc[1]) * CM,
                   (location_cm[2] - lc[2]) * CM)
    ob.rotation_euler = tuple(math.radians(a) for a in rot_rpy_deg)
    if bevel:
        mod = ob.modifiers.new("bevel", "BEVEL")
        mod.width = 0.0035
        mod.segments = 2
        mod.limit_method = "ANGLE"
        mod.angle_limit = math.radians(35)
    return ob


def make_box(name, mn, mx, mat_key):
    size = [mx[i] - mn[i] for i in range(3)]
    center = [(mx[i] + mn[i]) / 2.0 for i in range(3)]
    part = {"type": "box", "size": size, "offset": [0, 0, 0]}
    ob = new_part(name, part, get_mat(mat_key))
    ob.location = tuple(c * CM for c in center)
    ob["category_id"] = CATEGORY_STRUCTURE
    return ob


def build_room(scene):
    floor = scene["room"]["floor"]
    make_box("room_floor", floor["min"], floor["max"], "floor")
    for i, w in enumerate(scene["room"]["walls"]):
        make_box(f"room_wall_{i}", w["min"], w["max"], "wall")


def build_container(scene):
    c = scene["container"]
    for pan in c["panels"]:
        make_box(pan["name"], pan["min"], pan["max"], pan["material"])
    for door in c.get("doors", []):
        hx, hy = door["hinge_xy"]
        ang = math.radians(door["open_angle_deg"])
        sign = door["sign"]
        half = door["width_cm"] / 2.0
        cx = hx + sign * half * math.cos(ang)
        cy = hy + half * math.sin(ang)
        z0, z1 = door["z_range_cm"]
        parts = [{"type": "box", "size": [door["width_cm"], door["thickness_cm"], z1 - z0],
                  "offset": [0, 0, 0]}]
        ob = make_object(door["name"], parts, MATERIALS["wood_light"]["color"],
                         [cx, cy, (z0 + z1) / 2.0], rot_rpy_deg=(0, 0, math.degrees(ang) * sign))
        # handle
        handle = make_object(door["name"] + "_handle",
                             [{"type": "box", "size": [2.0, 2.0, 12.0], "offset": [0, 0, 0]}],
                             (0.75, 0.76, 0.78),
                             [cx + sign * (half - 4.0) * math.cos(ang),
                              cy + (half - 4.0) * math.sin(ang),
                              (z0 + z1) / 2.0],
                             rot_rpy_deg=(0, 0, math.degrees(ang) * sign))
    outlet = c.get("outlet")
    if outlet:
        ox0, ox1 = outlet["x_range_cm"]
        oz0, oz1 = outlet["z_range_cm"]
        y = outlet["y_cm"]
        make_box("outlet_plate", [ox0, y - 0.4, oz0], [ox1, y, oz1], "stone")
        if outlet.get("socket"):
            mid = (ox0 + ox1) / 2.0
            for dz in (-2.0, 2.0):
                make_box(f"socket_{dz}", [mid - 2.0, y, oz0 + 4 + dz - 1.5],
                         [mid + 2.0, y + 0.6, oz0 + 4 + dz + 1.5], "floor")


def build_objects(objects):
    TARGET_OBJECTS.update(o["instance_id"] for o in objects)
    for o in objects:
        base = o["color_rgb"]
        make_object(o["instance_id"], o["parts"], base, o["pose"]["center_cm"], bevel=True)


def verify_object_poses(objects, tol_cm=0.5):
    """Regression guard: rendered world bbox must match objects.json bbox.

    Catches the classic "mesh origin at the bottom face vs pose is bbox centre"
    bug, which lifts every object by half its height.
    """
    bpy.context.view_layer.update()
    bad = []
    for o in objects:
        ob = bpy.data.objects.get(o["instance_id"])
        if ob is None:
            continue
        ws = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        zmin = min(v.z for v in ws) / CM
        exp = o["bbox_cm"]["min"][2]
        if abs(zmin - exp) > tol_cm:
            bad.append((o["instance_id"], round(zmin, 2), exp))
    if bad:
        raise RuntimeError(f"[03] pose mismatch (rendered zmin vs expected): {bad[:6]}")
    print(f"[03] pose check ok for {len(objects)} objects")


def add_lights(scene):
    world = bpy.context.scene.world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.62, 0.64, 0.68, 1.0)
    bg.inputs[1].default_value = 0.9

    sun = bpy.data.lights.new("sun", type="SUN")
    sun.energy = 2.6
    sun.angle = math.radians(8)
    sun_ob = bpy.data.objects.new("sun", sun)
    bpy.context.collection.objects.link(sun_ob)
    sun_ob.rotation_euler = (math.radians(52), 0, math.radians(158))

    def area(name, pos, target, energy, size):
        d = bpy.data.lights.new(name, type="AREA")
        d.energy = energy
        d.size = size
        ob = bpy.data.objects.new(name, d)
        bpy.context.collection.objects.link(ob)
        ob.location = [v * CM for v in pos]
        direction = Vector([v * CM for v in target]) - Vector(ob.location)
        ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    if scene["scene_id"].startswith("kitchen"):
        area("key", [60, 300, 250], [60, 40, 70], 1200, 220)
        area("fill", [-180, 220, 190], [0, 30, 90], 700, 200)
        area("rim", [230, 120, 200], [150, 20, 95], 500, 160)
    else:
        area("key", [40, 380, 300], [0, 60, 70], 2200, 300)
        area("fill", [-260, 300, 220], [0, 60, 80], 1100, 260)
        area("rim", [270, 120, 260], [60, 30, 100], 900, 200)


def camera_matrix(pos_cm, target_cm):
    pos = Vector([v * CM for v in pos_cm])
    target = Vector([v * CM for v in target_cm])
    direction = target - pos
    rot = direction.to_track_quat("-Z", "Y").to_matrix().to_4x4()
    mat = Matrix.Translation(pos) @ rot
    return np.array(mat)


def main():
    rel = os.environ.get("SPATIALFIT_SCENE", "out/kitchen_001")
    scene_dir = rel if os.path.isabs(rel) else os.path.join(ROOT, rel)
    with open(os.path.join(scene_dir, "scene.json"), encoding="utf-8") as f:
        scene = json.load(f)
    with open(os.path.join(scene_dir, "objects.json"), encoding="utf-8") as f:
        objects = json.load(f)

    bproc.init()
    # start from an empty scene
    for ob in list(bpy.data.objects):
        if ob.type in {"MESH", "LIGHT"}:
            bpy.data.objects.remove(ob, do_unlink=True)
    bproc.renderer.set_max_amount_of_samples(64)
    bproc.renderer.set_noise_threshold(0.01)
    try:
        bproc.renderer.set_denoiser("OPTIX")
    except Exception:
        bproc.renderer.set_denoiser("OPENIMAGEDENOISE")
    bproc.renderer.set_output_format("PNG", color_depth=8)

    build_room(scene)
    build_container(scene)
    build_objects(objects)
    verify_object_poses(objects)
    add_lights(scene)

    cams = scene["cameras"]
    for cam in cams:
        bproc.camera.set_intrinsics_from_blender_params(
            lens=cam["lens_mm"], lens_unit="MILLIMETERS", image_width=1280, image_height=960)
        bproc.camera.add_camera_pose(camera_matrix(cam["position_cm"], cam["target_cm"]))
    K = np.array(bproc.camera.get_intrinsics_as_K_matrix())

    out_dir = os.path.join(scene_dir, "render")
    os.makedirs(out_dir, exist_ok=True)

    # NOTE: BlenderProc's render(return_data=True) loads each written file into a
    # numpy array and then *deletes* it (load_output_file(remove=True)).  We render
    # into a throw-away scratch dir and re-save the returned arrays ourselves so
    # that rgb/depth/instance artefacts actually persist on disk.
    tmp_render = os.path.join(out_dir, "_scratch")
    os.makedirs(tmp_render, exist_ok=True)

    bproc.renderer.enable_depth_output(activate_antialiasing=False, output_dir=tmp_render,
                                       file_prefix="depth_")
    bproc.renderer.enable_segmentation_output(map_by=["instance", "category_id", "name"],
                                              default_values={"category_id": 0},
                                              output_dir=tmp_render, file_prefix="segraw_")

    # instance pass_index -> {name, category} (stable, matches instance_XXXX.npy ids)
    inst_map_global = {}
    for _o in bpy.data.objects:
        if _o.type == "MESH" and getattr(_o, "pass_index", 0) > 0:
            inst_map_global[str(int(_o.pass_index))] = {
                "name": _o.name,
                "category_id": int(_o.get("category_id", 0)),
            }

    t0 = time.time()
    data = bproc.renderer.render(output_dir=tmp_render, file_prefix="rgb_")
    dt = time.time() - t0

    from PIL import Image

    def palette(i):
        h = (i * 0.61803398875) % 1.0
        s = 0.62
        v = 0.92 if i > 0 else 0.0
        c = v * s
        x = c * (1 - abs((h * 6) % 2 - 1))
        m = v - c
        r, g, b = [(c, x, 0), (x, c, 0), (0, c, x), (0, x, c), (x, 0, c), (c, 0, x)][int(h * 6) % 6]
        return np.array([r + m, g + m, b + m])

    def save_exr(path, arr2d):
        """Write a single-channel float depth field to a float EXR via Blender."""
        h, w = arr2d.shape
        img = bpy.data.images.new(os.path.basename(path), width=w, height=h, float_buffer=True)
        rgba = np.ones((h, w, 4), dtype=np.float32)
        safe = np.nan_to_num(arr2d, nan=0.0, posinf=0.0, neginf=0.0)
        rgba[:, :, 0] = safe
        rgba[:, :, 1] = safe
        rgba[:, :, 2] = safe
        rgba[:, :, 3] = 1.0
        img.pixels = rgba[::-1].ravel().tolist()  # Blender buffers are bottom-up
        img.file_format = "OPEN_EXR"
        img.filepath_raw = path
        img.save()
        bpy.data.images.remove(img)

    colors = data["colors"]
    depths = data.get("depth", [None] * len(colors))
    inst_raw = data.get("instance_segmaps", [None] * len(colors))
    cat_raw = data.get("category_id_segmaps", [None] * len(colors))
    attr_maps = data.get("instance_attribute_maps", [None] * len(colors))

    for i, cam in enumerate(cams):
        # ---- RGB (uint8, top-down) ----
        rgb = np.asarray(colors[i])
        if rgb.ndim == 4:  # stereo safety
            rgb = rgb[0]
        rgb8 = rgb.astype(np.uint8)
        Image.fromarray(rgb8).save(os.path.join(out_dir, f"rgb_{i:04d}.png"))

        # ---- depth (metres, float32) : EXR + exact NPY ----
        depth = depths[i]
        if depth is not None:
            depth = np.asarray(depth, dtype=np.float32).squeeze()
            np.save(os.path.join(out_dir, f"depth_{i:04d}.npy"), depth)
            save_exr(os.path.join(out_dir, f"depth_{i:04d}.exr"), depth)

        # ---- instance segmentation (colourised + raw ids) ----
        inst = inst_raw[i]
        if inst is not None:
            inst = np.asarray(inst).astype(np.int64).squeeze()
            np.save(os.path.join(out_dir, f"instance_{i:04d}.npy"), inst)
            rgbseg = np.zeros((inst.shape[0], inst.shape[1], 3), dtype=np.uint8)
            for k in np.unique(inst):
                if k == 0:
                    continue
                rgbseg[inst == k] = (palette(int(k)) * 255).astype(np.uint8)
            Image.fromarray(rgbseg).save(os.path.join(out_dir, f"seg_{i:04d}.png"))

        pose = bproc.camera.get_camera_pose(frame=i)
        cam_rec = {
            "camera_id": cam["id"],
            "role": cam["role"],
            "image": f"rgb_{i:04d}.png",
            "depth_exr": f"depth_{i:04d}.exr",
            "depth_npy": f"depth_{i:04d}.npy",
            "segmentation": f"seg_{i:04d}.png",
            "instance_npy": f"instance_{i:04d}.npy",
            "width": int(rgb8.shape[1]),
            "height": int(rgb8.shape[0]),
            "K": [[float(v) for v in row] for row in K],
            "cam2world": [[float(v) for v in row] for row in pose],
            "world2cam": [[float(v) for v in row] for row in np.linalg.inv(np.array(pose))],
            "position_cm": cam["position_cm"],
            "target_cm": cam["target_cm"],
            "lens_mm": cam["lens_mm"],
            "depth_unit": "meter",
            "unit": "cm",
            "camera_convention": "OpenGL: x right, y up, z backwards (Blender)",
        }
        with open(os.path.join(out_dir, f"{cam['id']}.json"), "w", encoding="utf-8") as f:
            json.dump(cam_rec, f, ensure_ascii=False, indent=2)

    with open(os.path.join(out_dir, "instance_map.json"), "w", encoding="utf-8") as f:
        json.dump(inst_map_global, f, ensure_ascii=False, indent=2)

    # tidy scratch dir (may hold nothing now, but be safe)
    for _f in os.listdir(tmp_render):
        try:
            os.remove(os.path.join(tmp_render, _f))
        except OSError:
            pass
    try:
        os.rmdir(tmp_render)
    except OSError:
        pass

    scene["rendered_cameras"] = [
        {"id": c["id"], "image": f"rgb_{i:04d}.png", "depth": f"depth_{i:04d}.exr",
         "segmentation": f"seg_{i:04d}.png"} for i, c in enumerate(cams)]
    scene["render_meta"] = {"engine": "CYCLES", "samples": 64, "resolution": [1280, 960],
                            "denoiser": "OPTIX", "render_seconds": round(dt, 1),
                            "blender": bpy.app.version_string}
    with open(os.path.join(scene_dir, "scene.json"), "w", encoding="utf-8") as f:
        json.dump(scene, f, ensure_ascii=False, indent=2)

    print(f"[03] {scene['scene_id']}: rendered {len(cams)} views in {dt:.1f}s -> {out_dir}")
    for i in range(len(cams)):
        print(f"     rgb_{i:04d}.png  depth_{i:04d}.exr  seg_{i:04d}.png")


if __name__ == "__main__":
    main()
