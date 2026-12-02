"""PyBullet verification of every geometric claim.

Two checks per Fit question:
  1. place  - drop the object into the bay 0.5 cm above the deck and let it settle
  2. insert - kinematically sweep it in through the front opening

The physics world is built from the *same* ``panels`` that are rendered, so a
render/physics mismatch is impossible by construction.
"""
from __future__ import annotations

import math
from typing import Dict, List

import pybullet as p

CM = 0.01


def _box_shape(size_cm):
    return p.createCollisionShape(p.GEOM_BOX, halfExtents=[s * CM / 2.0 for s in size_cm])


def _obj_shape(obj):
    w, d, h = obj["size_cm"]
    if obj["rigid"] == "cylinder":
        return p.createCollisionShape(p.GEOM_CYLINDER, radius=w * CM / 2.0,
                                      height=h * CM, collisionFramePosition=[0, 0, 0])
    return _box_shape([w, d, h])


class Scene:
    def __init__(self, scene: Dict, objects: List[Dict], support_only: bool = False):
        self.scene = scene
        self.cid = p.connect(p.DIRECT)
        p.setGravity(0, 0, -9.81, physicsClientId=self.cid)
        p.setTimeStep(1.0 / 240.0, physicsClientId=self.cid)
        p.setPhysicsEngineParameter(numSolverIterations=80, physicsClientId=self.cid)
        self.static = []
        floor = scene["room"]["floor"]
        self._add_box(floor)
        for w in scene["room"]["walls"]:
            self._add_box(w)
        for pan in scene["container"]["panels"]:
            name = pan["name"]
            if support_only and name.startswith(("upright", "beam", "top_beam")):
                continue
            self._add_box(pan)
        # object collision shapes are cached per obj_id
        self._shapes: Dict[str, int] = {}
        self.objects = {o["obj_id"]: o for o in objects}

    def _add_box(self, b):
        mn, mx = b["min"], b["max"]
        size = [mx[i] - mn[i] for i in range(3)]
        center = [(mn[i] + mx[i]) / 2.0 * CM for i in range(3)]
        col = _box_shape(size)
        body = p.createMultiBody(baseMass=0, baseCollisionShapeIndex=col,
                                 basePosition=center, physicsClientId=self.cid)
        self.static.append(body)
        return body

    def shape(self, obj_id):
        if obj_id not in self._shapes:
            self._shapes[obj_id] = _obj_shape(self.objects[obj_id])
        return self._shapes[obj_id]

    def spawn(self, obj_id, pos_xyz_cm, rpy_deg=(0, 0, 0), mass=1.0):
        orn = p.getQuaternionFromEuler([math.radians(a) for a in rpy_deg])
        body = p.createMultiBody(
            baseMass=mass, baseCollisionShapeIndex=self.shape(obj_id),
            basePosition=[v * CM for v in pos_xyz_cm], baseOrientation=orn,
            physicsClientId=self.cid)
        p.changeDynamics(body, -1, lateralFriction=0.85, spinningFriction=0.02,
                         rollingFriction=0.02, restitution=0.0,
                         linearDamping=0.15, angularDamping=0.15, physicsClientId=self.cid)
        return body

    def penetrate(self, body):
        """Deepest current contact penetration (cm, positive = overlap)."""
        pts = p.getContactPoints(bodyA=body, physicsClientId=self.cid)
        if not pts:
            return 0.0
        return max(0.0, -min(pt[8] for pt in pts)) / CM

    def contacts_with(self, body):
        return len(p.getContactPoints(bodyA=body, physicsClientId=self.cid))

    def close(self):
        p.disconnect(physicsClientId=self.cid)


def _tilt_deg(body, cid):
    _, orn = p.getBasePositionAndOrientation(body, physicsClientId=cid)
    m = p.getMatrixFromQuaternion(orn)
    zx, zy, zz = m[2], m[5], m[8]
    return math.degrees(math.acos(max(-1.0, min(1.0, zz))))


def place_test(scene: Scene, obj_id: str, level: Dict, steps: int = 480) -> Dict:
    o = scene.objects[obj_id]
    w, d, h = o["size_cm"]
    x0, x1, y0, y1 = level["footprint_cm"]
    spawn = [(x0 + x1) / 2.0, (y0 + y1) / 2.0, level["z_floor_cm"] + 0.5 + h / 2.0]
    body = scene.spawn(obj_id, spawn)
    p.performCollisionDetection(physicsClientId=scene.cid)
    init_pen = scene.penetrate(body)
    max_pen = init_pen
    for _ in range(steps):
        p.stepSimulation(physicsClientId=scene.cid)
        max_pen = max(max_pen, scene.penetrate(body))
    pos, _ = p.getBasePositionAndOrientation(body, physicsClientId=scene.cid)
    pos = [v / CM for v in pos]
    drift = math.dist(pos, spawn)
    tilt = _tilt_deg(body, scene.cid)
    p.removeBody(body, physicsClientId=scene.cid)
    return {
        "spawn_cm": [round(v, 2) for v in spawn],
        "initial_penetration_cm": round(init_pen, 3),
        "max_penetration_cm": round(max_pen, 3),
        "final_pos_cm": [round(v, 2) for v in pos],
        "drift_cm": round(drift, 3),
        "tilt_deg": round(tilt, 2),
    }


def insertion_test(scene: Scene, obj_id: str, level: Dict, start_gap_cm: float = 40.0) -> Dict:
    o = scene.objects[obj_id]
    w, d, h = o["size_cm"]
    x0, x1, y0, y1 = level["footprint_cm"]
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    z = level["z_floor_cm"] + 0.5 + h / 2.0
    y_start = y1 + d / 2.0 + start_gap_cm
    body = scene.spawn(obj_id, [cx, y_start, z], mass=1.0)
    blocked_at = None
    steps = int(round((y_start - cy) / 0.5))
    for i in range(steps + 1):
        y = y_start - 0.5 * i
        p.resetBasePositionAndOrientation(body, [cx * CM, y * CM, z * CM], [0, 0, 0, 1],
                                          physicsClientId=scene.cid)
        p.performCollisionDetection(physicsClientId=scene.cid)
        if scene.penetrate(body) > 0.05:
            blocked_at = y
            break
    p.removeBody(body, physicsClientId=scene.cid)
    return {
        "insertion_blocked": blocked_at is not None,
        "blocked_at_y_cm": None if blocked_at is None else round(blocked_at, 2),
        "front_opening_y_cm": y1,
        "final_y_cm": round(y, 2),
    }


def run_scene(scene_dict: Dict, objects: List[Dict], qa: List[Dict]) -> Dict:
    cases, conseq = [], []
    sc = Scene(scene_dict, objects)
    try:
        for q in qa:
            if q["type"] != "fit":
                continue
            lv = next(l for l in scene_dict["container"]["levels"] if l["index"] == q["params"]["level"])
            pt = place_test(sc, q["params"]["object"], lv)
            it = insertion_test(sc, q["params"]["object"], lv)
            expected = q["answer"]
            fits_phys = (pt["max_penetration_cm"] < 0.3 and pt["tilt_deg"] < 3.0
                         and pt["drift_cm"] < 2.0 and not it["insertion_blocked"])
            observed = "yes" if fits_phys else "no"
            cases.append({
                "qid": q["qid"], "object": q["params"]["object"], "level": lv["index"],
                "expected": expected, "observed": observed,
                "consistent": observed == expected,
                "place": pt, "insertion": it,
            })
    finally:
        sc.close()

    # ---- consequence physics (support-isolated where the full rack would
    #      already reject the object for an unrelated constraint) -------------
    sc = Scene(scene_dict, objects, support_only=True)
    try:
        for q in qa:
            if q["type"] != "consequence" or q["params"]["kind"] != "stability":
                continue
            lv = next(l for l in scene_dict["container"]["levels"] if l["index"] == q["params"]["level"])
            o = sc.objects[q["params"]["object"]]
            w, d, h = o["size_cm"]
            x0, x1, y0, y1 = lv["footprint_cm"]
            front = y1 + q["params"]["overhang_cm"]
            cy = front - d / 2.0
            body = sc.spawn(q["params"]["object"], [(x0 + x1) / 2.0, cy, lv["z_floor_cm"] + 0.5 + h / 2.0])
            for _ in range(720):
                p.stepSimulation(physicsClientId=sc.cid)
            pos, _ = p.getBasePositionAndOrientation(body, physicsClientId=sc.cid)
            tilt = _tilt_deg(body, sc.cid)
            fell = (pos[2] / CM) < lv["z_floor_cm"] - 5.0
            stable = (not fell) and tilt < 8.0
            p.removeBody(body, physicsClientId=sc.cid)
            conseq.append({
                "qid": q["qid"], "kind": "stability", "object": q["params"]["object"],
                "level": lv["index"], "overhang_cm": q["params"]["overhang_cm"],
                "tilt_deg": round(tilt, 2), "fell_off": fell, "physically_stable": stable,
                "matches_answer": (("no" if stable else "yes") == q["answer"]),
            })
    finally:
        sc.close()

    return {
        "scene_id": scene_dict["scene_id"],
        "engine": f"pybullet API {p.getAPIVersion()}",
        "dt_s": 1.0 / 240.0,
        "fit_cases": cases,
        "consequence_cases": conseq,
        "summary": {
            "fit_total": len(cases),
            "fit_consistent": sum(c["consistent"] for c in cases),
            "consequence_total": len(conseq),
            "consequence_consistent": sum(c["matches_answer"] for c in conseq),
        },
    }
