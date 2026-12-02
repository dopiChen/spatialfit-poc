"""Parametric scene definitions (scene A: kitchen cabinet, scene B: warehouse rack).

All numbers are centimetres in a right-handed world:
    x -> right, y -> away from the back wall (towards the viewer), z -> up.
Origin of a container = centre of its footprint on the floor.
"""
from __future__ import annotations

from typing import Dict, List


def box(name: str, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float,
        material: str = "wood", group: str = "structure") -> Dict:
    return {
        "name": name,
        "min": [x0, y0, z0],
        "max": [x1, y1, z1],
        "material": material,
        "group": group,
    }


def level(index: int, z0: float, z1: float, footprint, floor: str, ceiling: str) -> Dict:
    x0, x1, y0, y1 = footprint
    return {
        "index": index,
        "z_floor_cm": z0,
        "z_ceiling_cm": z1,
        "clear_height_cm": round(z1 - z0, 3),
        "clear_width_cm": round(x1 - x0, 3),
        "clear_depth_cm": round(y1 - y0, 3),
        "footprint_cm": [x0, x1, y0, y1],
        "floor_panel": floor,
        "ceiling_panel": ceiling,
    }


# --------------------------------------------------------------------------- #
# Scene A - kitchen cabinet
# --------------------------------------------------------------------------- #
def kitchen_scene() -> Dict:
    t = 2.0            # panel thickness
    W, D, H = 80.0, 40.0, 115.0
    plinth_h = 5.0
    z_bottom0 = plinth_h
    z_bottom1 = z_bottom0 + t          # 7
    h1, h2, h3 = 28.0, 34.0, 40.0

    z1a, z1b = z_bottom1, z_bottom1 + h1            # 7 .. 35
    z2a, z2b = z1b + t, z1b + t + h2               # 37 .. 71
    z3a, z3b = z2b + t, z2b + t + h3               # 73 .. 113
    assert abs(z3b + t - H) < 1e-6, (z3b + t, H)

    panels = [
        box("plinth", -39, 39, 6, 40, 0, plinth_h, "wood_dark"),
        box("carcass_bottom", -38, 38, 2, 40, z_bottom0, z_bottom1, "wood"),
        box("side_left", -40, -38, 0, 40, plinth_h, H, "wood"),
        box("side_right", 38, 40, 0, 40, plinth_h, H, "wood"),
        box("back_panel", -38, 38, 0, 2, plinth_h, H, "wood"),
        box("shelf_1", -38, 38, 2, 40, z1b, z1b + t, "wood"),
        box("shelf_2", -38, 38, 2, 40, z2b, z2b + t, "wood"),
        box("top_panel", -40, 40, 0, 40, z3b, H, "wood"),
    ]

    footprint = (-38.0, 38.0, 2.0, 40.0)
    levels = [
        level(1, z1a, z1b, footprint, "carcass_bottom", "shelf_1"),
        level(2, z2a, z2b, footprint, "shelf_1", "shelf_2"),
        level(3, z3a, z3b, footprint, "shelf_2", "top_panel"),
    ]

    doors = [
        {"name": "door_left", "hinge_xy": [-40.0, 40.0], "width_cm": 39.6, "thickness_cm": 2.0,
         "z_range_cm": [6.0, 114.0], "open_angle_deg": 100.0, "sign": 1, "material": "wood_light"},
        {"name": "door_right", "hinge_xy": [40.0, 40.0], "width_cm": 39.6, "thickness_cm": 2.0,
         "z_range_cm": [6.0, 114.0], "open_angle_deg": 95.0, "sign": -1, "material": "wood_light"},
    ]

    counter = {"base": [-40 + 80, 0, 0, 60, 0, 88], "top": [40, 260, 0, 62, 88, 90]}
    panels += [
        box("counter_base", 40, 260, 0, 60, 0, 88, "wood_dark"),
        box("counter_top", 40, 260, 0, 62, 88, 90, "stone"),
        box("backsplash", 40, 260, 0, 2, 90, 100, "stone"),
    ]

    outlet = {"name": "wall_main", "x_range_cm": [150.0, 158.0], "z_range_cm": [96.0, 104.0],
              "y_cm": 1.6, "socket": True}

    scene = {
        "scene_id": "kitchen_001",
        "name": "厨房橱柜",
        "name_en": "kitchen cabinet",
        "source": "procedural-blender",
        "unit": "cm",
        "container": {
            "id": "cabinet_main",
            "category": "kitchen_cabinet",
            "label": "橱柜",
            "label_en": "kitchen cabinet",
            "outer_size_cm": [W, D, H],
            "opening_width_cm": 76.0,
            "opening_height_cm": None,
            "n_levels": 3,
            "levels": levels,
            "panels": panels,
            "doors": doors,
            "outlet": outlet,
        },
        "room": {
            "floor": box("floor", -320, 320, 0, 520, -2, 0, "floor"),
            "walls": [
                box("wall_back", -320, 320, -2, 0, 0, 280, "wall"),
                box("wall_left", -320, -318, 0, 520, 0, 280, "wall"),
                box("wall_right", 318, 320, 0, 520, 0, 280, "wall"),
            ],
        },
        "cameras": [
            {"id": "cam_0", "position_cm": [70.0, 430.0, 175.0], "target_cm": [60.0, 30.0, 70.0],
             "lens_mm": 30.0, "role": "wide"},
            {"id": "cam_1", "position_cm": [135.0, 275.0, 155.0], "target_cm": [5.0, 25.0, 62.0],
             "lens_mm": 32.0, "role": "container"},
            {"id": "cam_2", "position_cm": [-150.0, 240.0, 190.0], "target_cm": [55.0, 20.0, 65.0],
             "lens_mm": 24.0, "role": "oblique"},
        ],
        "meta": {
            "net_height_cm": [28.0, 34.0, 40.0],
            "opening_width_cm": 76.0,
            "spec_note": (
                "The idea note lists an 80x40x90 cm carcass, but the requested clear heights "
                "28+34+40=102 cm cannot fit into a 90 cm carcass.  We keep the three clear "
                "heights exact (they define every answer) and grow the carcass to 115 cm "
                "(5 plinth + 2 bottom + 28 + 2 + 34 + 2 + 40 + 2 top)."
            ),
            "container_visible_in_image": True,
        },
    }
    return scene


# --------------------------------------------------------------------------- #
# Scene B - warehouse rack
# --------------------------------------------------------------------------- #
def warehouse_scene() -> Dict:
    W, D, H = 120.0, 60.0, 150.0
    up_w, up_d = 10.0, 8.0
    deck1_bot, deck1_top = 12.0, 14.0
    h1, h2 = 32.0, 45.0
    beam1 = (deck1_top + h1, deck1_top + h1 + 3.0)      # 46 .. 49
    deck2 = (beam1[1], beam1[1] + 2.0)                  # 49 .. 51
    beam2_bot = deck2[1] + h2                            # 96
    beam2 = (beam2_bot, beam2_bot + 3.0)                # 96 .. 99
    assert abs(deck2[1] - 51.0) < 1e-9 and abs(beam2[1] - 99.0) < 1e-9

    panels = []
    for xs in (("left", -60.0, -50.0), ("right", 50.0, 60.0)):
        for ys, (y0, y1) in (("front", (0.0, up_d)), ("back", (D - up_d, D))):
            panels.append(box(f"upright_{xs[0]}_{ys}", xs[1], xs[2], y0, y1, 0, H, "steel"))
    panels += [
        box("deck_1", -50, 50, 0, D, deck1_bot, deck1_top, "deck"),
        box("beam_1_front", -50, 50, 0, 6, beam1[0], beam1[1], "steel"),
        box("beam_1_back", -50, 50, D - 6, D, beam1[0], beam1[1], "steel"),
        box("deck_2", -50, 50, 0, D, deck2[0], deck2[1], "deck"),
        box("beam_2_front", -50, 50, 0, 6, beam2[0], beam2[1], "steel"),
        box("beam_2_back", -50, 50, D - 6, D, beam2[0], beam2[1], "steel"),
        box("top_beam_front", -60, 60, 0, 6, H - 2, H, "steel"),
        box("top_beam_back", -60, 60, D - 6, D, H - 2, H, "steel"),
        box("floor_marking", -350, 350, 80, 82, 0, 0.4, "marking"),
    ]

    footprint = (-50.0, 50.0, 0.0, D)
    levels = [
        level(1, deck1_top, beam1[0], footprint, "deck_1", "beam_1_front"),
        level(2, deck2[1], beam2[0], footprint, "deck_2", "beam_2_front"),
    ]

    scene = {
        "scene_id": "warehouse_001",
        "name": "仓储货架",
        "name_en": "warehouse rack",
        "source": "procedural-blender",
        "unit": "cm",
        "container": {
            "id": "rack_main",
            "category": "warehouse_rack",
            "label": "货架",
            "label_en": "warehouse rack",
            "outer_size_cm": [W, D, H],
            "opening_width_cm": 100.0,
            "opening_height_cm": None,
            "n_levels": 2,
            "levels": levels,
            "panels": panels,
            "doors": [],
            "outlet": None,
            "fork_gap_cm": deck1_bot,
        },
        "room": {
            "floor": box("floor", -400, 400, -40, 600, -2, 0, "floor"),
            "walls": [
                box("wall_back", -400, 400, -44, -42, 0, 340, "wall"),
            ],
        },
        "cameras": [
            {"id": "cam_0", "position_cm": [0.0, 520.0, 230.0], "target_cm": [0.0, 80.0, 70.0],
             "lens_mm": 30.0, "role": "wide"},
            {"id": "cam_1", "position_cm": [235.0, 320.0, 165.0], "target_cm": [0.0, 55.0, 58.0],
             "lens_mm": 32.0, "role": "container"},
            {"id": "cam_2", "position_cm": [-245.0, 360.0, 250.0], "target_cm": [15.0, 80.0, 65.0],
             "lens_mm": 26.0, "role": "oblique"},
        ],
        "meta": {
            "net_height_cm": [32.0, 45.0],
            "opening_width_cm": 100.0,
            "fork_gap_cm": deck1_bot,
            "container_visible_in_image": True,
        },
    }
    return scene


# --------------------------------------------------------------------------- #
# Object placement for rendering (true-scale stage, not the answer itself)
# --------------------------------------------------------------------------- #
PLACEMENTS = {
    "kitchen_001": [
        {"obj_id": "pot", "role": "placed", "support": "level_2", "center_cm": [0.0, 21.0, 50.0]},
        {"obj_id": "cereal_box", "role": "placed", "support": "level_3", "center_cm": [-16.0, 20.0, 88.0]},
        {"obj_id": "bottle", "role": "candidate", "support": "counter", "center_cm": [55.0, 16.0, 105.5]},
        {"obj_id": "thermos", "role": "candidate", "support": "counter", "center_cm": [95.0, 16.0, 112.0]},
        {"obj_id": "air_fryer", "role": "candidate", "support": "counter", "center_cm": [150.0, 20.0, 108.0]},
        {"obj_id": "cutting_board", "role": "candidate", "support": "counter", "center_cm": [212.0, 16.0, 91.5]},
    ],
    "warehouse_001": [
        {"obj_id": "crate", "role": "placed", "support": "level_2", "center_cm": [0.0, 30.0, 68.0]},
        {"obj_id": "foam_box", "role": "placed", "support": "level_1", "center_cm": [-5.0, 30.0, 28.0]},
        {"obj_id": "pallet", "role": "candidate", "support": "floor", "center_cm": [0.0, 150.0, 15.0]},
        {"obj_id": "carton", "role": "candidate", "support": "floor", "center_cm": [-150.0, 110.0, 24.0]},
        {"obj_id": "drum", "role": "candidate", "support": "floor", "center_cm": [130.0, 105.0, 21.0]},
        {"obj_id": "long_bin", "role": "candidate", "support": "floor", "center_cm": [-40.0, 250.0, 11.0]},
    ],
}


# --------------------------------------------------------------------------- #
# Task sheets: 8 Fit + 4 Measure + 3 Consequence per scene
# --------------------------------------------------------------------------- #
TASKS = {
    "kitchen_001": [
        {"type": "fit", "object": "cereal_box", "level": 3, "bucket": "positive"},
        {"type": "fit", "object": "pot", "level": 2, "bucket": "positive"},
        {"type": "fit", "object": "pot", "level": 3, "bucket": "positive"},
        {"type": "fit", "object": "thermos", "level": 1, "bucket": "negative"},
        {"type": "fit", "object": "thermos", "level": 2, "bucket": "negative"},
        {"type": "fit", "object": "air_fryer", "level": 1, "bucket": "negative"},
        {"type": "fit", "object": "cutting_board", "level": 2, "bucket": "critical"},
        {"type": "fit", "object": "cereal_box", "level": 1, "bucket": "critical"},

        {"type": "measure", "kind": "height", "object": "cereal_box", "level": 2},
        {"type": "measure", "kind": "height", "object": "thermos", "level": 3},
        {"type": "measure", "kind": "width", "object": "cutting_board", "level": 2},
        {"type": "measure", "kind": "width", "object": "pot", "level": 1},

        {"type": "consequence", "kind": "door_swing", "object": "air_fryer",
         "pose_xy": [-16.0, 78.0], "door": "door_left"},
        {"type": "consequence", "kind": "outlet_coverage", "object": "air_fryer",
         "pose_xy": [150.0, 20.0], "outlet": "wall_main"},
        {"type": "consequence", "kind": "stability", "object": "pot", "level": 2, "overhang_cm": 6.0},
    ],
    "warehouse_001": [
        {"type": "fit", "object": "crate", "level": 2, "bucket": "positive"},
        {"type": "fit", "object": "foam_box", "level": 1, "bucket": "positive"},
        {"type": "fit", "object": "foam_box", "level": 2, "bucket": "positive"},
        {"type": "fit", "object": "carton", "level": 1, "bucket": "negative"},
        {"type": "fit", "object": "drum", "level": 1, "bucket": "negative"},
        {"type": "fit", "object": "long_bin", "level": 2, "bucket": "negative"},
        {"type": "fit", "object": "drum", "level": 2, "bucket": "critical"},
        {"type": "fit", "object": "pallet", "level": 1, "bucket": "critical"},

        {"type": "measure", "kind": "height", "object": "carton", "level": 2},
        {"type": "measure", "kind": "height", "object": "drum", "level": 2},
        {"type": "measure", "kind": "width", "object": "pallet", "level": 1},
        {"type": "measure", "kind": "width", "object": "crate", "level": 2},

        {"type": "consequence", "kind": "stability", "object": "foam_box", "level": 1, "overhang_cm": 30.0},
        {"type": "consequence", "kind": "top_access", "object": "drum", "level": 2, "need_cm": 10.0},
        {"type": "consequence", "kind": "fork_entry", "object": "pallet", "level": 1,
         "fork_thickness_cm": 10.0},
    ],
}


def all_scenes() -> List[Dict]:
    return [kitchen_scene(), warehouse_scene()]
