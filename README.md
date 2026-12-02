# SpatialFit POC — BlenderProc 空间适配数据集（厨房橱柜 / 仓储货架）

一个可复现的 **空间适配（SpatialFit）** 概念验证：用参数化 3D 场景 + BlenderProc/Cycles
渲染 + PyBullet 物理复核，产出 **2 个场景、共 30 条中文 QA**
（每场景 **8 Fit + 4 Measure + 3 Consequence**）。所有答案都由 `scene.json` /
`objects.json` 里的**物理尺寸确定性推导**，并由独立脚本 `05_evaluate.py` 逐条复算校验。

- 场景 A · 厨房橱柜：三层净高 **28 / 34 / 40 cm**
- 场景 B · 仓储货架：两层净高 **32 / 45 cm**，开口宽 **100 cm**
- Fit 模板题（严格使用）：`{object}能放进{container}的第{level}层吗？`

---

## 1. 交付物清单

```
spatialfit-poc/
├── README.md                        ← 本文件
├── 空间适配数据集-SpatialFit.md      ← 需求/idea note 原文
├── spatialfit/                      ← 纯 Python 库（无渲染依赖，可单测）
│   ├── spec.py        场景几何 + 物体摆位 + 30 条任务表（TASKS）
│   ├── catalog.py     12 个程序化物体的精确尺寸与图元（bbox 自校验）
│   ├── geometry.py    Fit / Measure / Consequence 确定性求解器
│   ├── tasks.py       中文模板 → QA 记录（答案来自 geometry.py）
│   ├── physics.py     PyBullet 放置 + 插入 + 稳定性复核
│   └── util.py        JSON/JSONL 读写
├── scripts/
│   ├── 01_build_scenes.py   生成 scene.json / objects.json
│   ├── 02_physics.py        PyBullet 复核 → collision_report.json
│   ├── 03_render.py         BlenderProc 渲染 3 视角（须用 blenderproc run）
│   ├── 04_make_qa.py        生成 qa.jsonl / qa_all.jsonl / qa_stats.json
│   ├── 05_evaluate.py       独立复算 + 全量自检（394 项断言）
│   ├── 06_make_docs.py      生成 QA 预览 + 渲染拼图 + artefact manifest
│   ├── 07_vlm_baseline.py   Qwen3-VL 2B/4B 推理基线（image / meta）
│   └── 08_vlm_report.py     生成 VLM 基线报告（Markdown + 自包含 HTML）
├── docs/
│   ├── QA_preview.md                ← 30 题中文可读预览（自动生成）
│   ├── artifact_manifest.json       ← 全部产物的大小/哈希清单（自动生成）
│   └── renders/
│       ├── kitchen_001_views.png    ← 场景 A 三视角拼图
│       └── warehouse_001_views.png  ← 场景 B 三视角拼图
├── report/
│   ├── VLM_BASELINE.html            ← Qwen3-VL 基线报告（推荐，图片内嵌）
│   ├── VLM_BASELINE.md              同名 Markdown 版
│   ├── vlm_summary.json             四组运行的汇总指标
│   ├── preds_qwen3vl-{2b,4b}_{image,meta}.jsonl  逐题预测
│   └── assets/                      场景拼图 / 规格图 / 示例裁剪
└── out/
    ├── qa_all.jsonl                 30 条 QA（合并）
    ├── qa_stats.json                统计
    ├── kitchen_001/
    │   ├── scene.json  objects.json  qa.jsonl  collision_report.json
    │   └── render/   rgb_*.png  depth_*.exr  depth_*.npy  seg_*.png
    │                 instance_*.npy  cam_*.json  instance_map.json
    └── warehouse_001/  （同上结构）
```

---

## 2. 场景规格

### 场景 A · 厨房橱柜（`kitchen_001`）

| 项目 | 数值 |
|---|---|
| 容器外廓 (W×D×H) | 80 × 40 × 115 cm |
| 净开口宽 | 76 cm（80 − 两侧各 2 cm 侧板） |
| 净深 | 38 cm（40 − 2 cm 背板） |
| 层数 / 净高 | 3 层 / **28、34、40 cm** |
| 门 | 左、右双开门（用于 door-swing 后果题） |
| 台面 / 插座 | 台面高 90 cm；墙上有插座（用于 outlet 后果题） |

6 个候选物体（cm，宽×深×高）：麦片盒 19×8×30、汤锅 28×25×26、玻璃瓶 8×8×31、
空气炸锅 32×36×36、保温壶 11×11×44、案板 74×28×3。

### 场景 B · 仓储货架（`warehouse_001`）

| 项目 | 数值 |
|---|---|
| 容器外廓 (W×D×H) | 120 × 60 × 150 cm |
| 净开口宽 | **100 cm**（四根立柱各 10 cm，120 − 2×10） |
| 净深 | 60 cm |
| 层数 / 净高 | 2 层 / **32、45 cm** |
| 叉车入叉净空 | 12 cm（底层 deck 离地） |

6 个候选物体（cm）：托盘 110×80×30、周转箱 90×55×34、纸箱 60×50×48、
泡沫箱 70×50×28、圆柱桶 58×58×42、长条周转箱 105×40×22。

> **关于 90 cm 的说明**：需求原文举例外廓 80×40×**90** cm，但三层净高
> 28+34+40 = **102 cm** 本身已超过 90 cm，几何上不可能。为了让**所有答案所依赖的
> 净高严格保持 28/34/40 cm**，我们把柜体加高到 **115 cm**
> （5 踢脚 + 2 底板 + 28 + 2 隔板 + 34 + 2 隔板 + 40 + 2 顶板）。该决定记录在
> `out/kitchen_001/scene.json → meta.spec_note`。

---

## 3. 题目构成

| 场景 | Fit | Measure | Consequence | 合计 |
|---|---:|---:|---:|---:|
| A 厨房橱柜 | 8 | 4 | 3 | 15 |
| B 仓储货架 | 8 | 4 | 3 | 15 |
| **合计** | **16** | **8** | **6** | **30** |

每个场景的 8 道 Fit 固定为 **3 正例 + 3 负例 + 2 临界**（全量 6 / 6 / 4）。
完整题目见 [`docs/QA_preview.md`](docs/QA_preview.md)。

**Fit 模板（16 条全部严格匹配）**：

```
{object}能放进{container}的第{level}层吗？
例：麦片盒能放进橱柜的第3层吗？
    托盘能放进货架的第1层吗？
```

---

## 4. 答案如何生成（关键设计）

单位统一为 **cm**；物体按“正规正放姿态”的紧包围盒 `(宽 W, 深 D, 高 H)` 与层的
`(净宽, 净深, 净高)` 比较。

- **Fit（三值规则）**
  - 任一余量 `≤ −1 cm` → `不能`（`no`）
  - 所有余量 `≥ +1 cm` → `能`（`yes`）
  - 若最小余量落在 `(−1, +1)` → `critical` 临界带（本数据集 30 题中实际未出现；
    求解器保留该分支并会标记）
  - 任务表里的 `bucket = positive/negative/critical` 是**难度设计标签**：
    `critical` 指最紧约束余量绝对值 `< 3 cm` 的“贴边”题，答案仍由上述规则给出
    yes/no（例如案板宽 74 对 76 cm 开口，余量 +2 cm → 能）。
- **Measure**：`净尺寸 − 物体同向尺寸`，输出差值绝对值（cm）与方向词。
- **Consequence**：
  - `door_swing`：门板扫掠线段与物体平面矩形求交，得最大可开启角（≥90° 记能完全打开）。
  - `outlet_coverage`：物体在台面上的正面矩形对插座矩形的遮挡率（≥50% 记挡住）。
  - `stability`：物体重心投影是否落在“支撑面∩物体底面”内（在外记翻倒）。
  - `top_access`：层净高 − 物体高 = 顶部余量，与所需 10 cm 比较。
  - `fork_entry`：底层离地净空 vs 货叉厚度。

**答案不手写**：`tasks.py` 只负责套中文模板，数值一律来自 `geometry.py`；
`05_evaluate.py` 不读 `evidence`/`answer`，而是从原始尺寸**重新推导**后比对。

---

## 5. 运行环境

| 组件 | 版本 / 路径 |
|---|---|
| Python 环境 | `/disk/chenlt/envs/spatialfit`（Python 3.11） |
| BlenderProc | `2.8.0` |
| Blender | `4.2.1 LTS`，`/disk/chenlt/blender/blender-4.2.1-linux-x64` |
| PyBullet | `3.2.7`（API `202010061`） |
| 渲染后端 | Cycles + OptiX 降噪，NVIDIA RTX 4090 |

> 注意：`blenderproc` **只能**经由 `blenderproc run` 启动（直接 `python -c "import blenderproc"`
> 会主动报错）。因此只有 `03_render.py` 需要用 `blenderproc run`，其余脚本用普通
> `python` 即可。

---

## 6. 复现命令（按此顺序）

```bash
cd /disk/chenlt/spatial/spatialfit-poc
PY=/disk/chenlt/envs/spatialfit/bin/python

# 1) 生成场景几何与物体
$PY scripts/01_build_scenes.py

# 2) 生成 30 条 QA（8+4+3 / 场景）
$PY scripts/04_make_qa.py

# 3) PyBullet 复核所有 Fit + 稳定性后果
$PY scripts/02_physics.py

# 4) 渲染两个场景（每个 3 视角；必须用 blenderproc run）
SPATIALFIT_SCENE=out/kitchen_001 \
  /disk/chenlt/envs/spatialfit/bin/blenderproc run scripts/03_render.py \
  --blender-install-path /disk/chenlt/blender
SPATIALFIT_SCENE=out/warehouse_001 \
  /disk/chenlt/envs/spatialfit/bin/blenderproc run scripts/03_render.py \
  --blender-install-path /disk/chenlt/blender

# 5) 独立复算 + 全量自检（应输出 RESULT: PASS）
$PY scripts/05_evaluate.py

# 6) 重新生成 docs（QA 预览 / 渲染拼图 / manifest）
$PY scripts/06_make_docs.py
```

单场景渲染约 12–16 s（1280×960，64 samples，OptiX）。整条流水线在本机约 1 分钟。

---

## 7. 数据 schema

### `out/<scene>/scene.json`
- `container`：`label`、`outer_size_cm`、`opening_width_cm`、`levels[]`
  （每层 `index / z_floor_cm / z_ceiling_cm / clear_height_cm / clear_width_cm /
  clear_depth_cm / footprint_cm`）、`panels[]`、`doors[]`、`outlet`、`fork_gap_cm`
- `room`、`cameras[]`（`id / position_cm / target_cm / lens_mm / role`）
- `meta`：`net_height_cm`、`opening_width_cm`、`spec_note` 等
- 渲染后追加 `rendered_cameras[]` 与 `render_meta`

### `out/<scene>/objects.json`（list）
每个物体：`obj_id`、`label`、`rigid`、**`size_cm`**（答案唯一来源）、`parts[]`（图元）、
`pose`（仅渲染摆位，**不作答案**）、`bbox_cm`、`role`。

### `out/<scene>/qa.jsonl` / `out/qa_all.jsonl`
每题：`qid`、`scene_id`、`type`（fit/measure/consequence）、`subtype`、`template`、
`question`、`answer`、`answer_text`、`hard_level`、`evidence{}`、`params{}`、
`images[]`、`camera_params[]`，Fit 另有 `bucket`。

### `out/<scene>/collision_report.json`
`fit_cases[]`（`expected/observed/consistent`，含放置穿透、漂移、倾斜与插入是否被挡）、
`consequence_cases[]`（稳定性倾斜/跌落）、`summary`。

### 渲染目录 `out/<scene>/render/`
`rgb_0000..0002.png`、`depth_0000..0002.exr`（浮点，单位 **米**）、
`depth_0000..0002.npy`（无损精确深度）、`seg_0000..0002.png`（实例着色）、
`instance_0000..0002.npy`（原始实例 id）、`cam_0..2.json`（K + cam2world/world2cam）、
`instance_map.json`（实例 id → `{name, category_id}`）。

---

## 8. 验证结果

`python scripts/05_evaluate.py` 当前输出 **`RESULT: PASS`（394 项断言全绿）**，
覆盖：题量构成、模板逐字匹配、场景净高/开口宽与需求一致、逐题独立复算、
evidence 数值自洽、渲染产物存在且尺寸正确、物理报告全一致。

| 场景 | Fit 物理一致 | 稳定性后果 | 渲染 |
|---|---|---|---|
| kitchen_001 | **8 / 8** | 1 / 1 | 3 视角（rgb/depth/seg） |
| warehouse_001 | **8 / 8** | 1 / 1 | 3 视角（rgb/depth/seg） |

值得注意的边界样例：
- **托盘 @ 货架第 1 层**：高度余量 +2 cm（`能`的高度条件），但托盘深 30 cm
  **大于叉车入叉净空 12 cm**，插入仿真在进入前被挡 → 最终判 `不能`（几何+物理双证）。
- **圆柱桶 @ 货架第 2 层**：深度余量 +2 cm 的贴边正例，物理放置与插入均通过。
- **泡沫箱 @ 第 1 层外沿悬出 30 cm**：重心越过支撑面 → 物理仿真倾斜 27.3° 并翻倒，
  与“会翻倒”答案一致。

---

## 9. 已知取舍与实现备注

- **程序化图元优先**：物体由 box/cylinder 拼装，未接入 GSO/ABO GLB，便于脱机复现且
  保证「渲染网格 = 碰撞网格 = 答案尺寸」。替换为真实资产只需在 `catalog.py` 把
  `parts` 改为 `{"glb": path, "size": [...]}`，下游无需改动。
- **厨房开口 76 cm** 是由 80 cm 外廓减两侧各 2 cm 侧板推导；需求未单独给厨房开口宽。
- **BlenderProc 渲染落盘的一个坑**：`bproc.renderer.render(return_data=True)` 在把文件
  读成 numpy 后会 **删除** 磁盘文件（`load_output_file(remove=True)`）。因此
  `03_render.py` 先渲染到临时目录取回数组，再自行写回 `rgb/depth/seg`，避免“渲染成功但
  没有图”的假成功。
- **渲染定位修正（2026-12-01）**：`catalog.py` 的 `parts.offset` 以物体**底面**为局部原点，
  而 `pose.center_cm` 是 **bbox 中心**。早期 `03_render.py` 直接把 `center_cm` 赋给物体原点，
  导致所有可移动物体被抬高 h/2（锅 +13 cm、保温壶 +22 cm、托盘 +15 cm），看起来“浮在
  台面/地板上”。现已在 `make_object()` 中减去 parts 的 bbox 中心，并新增
  `verify_object_poses()` 回归检查：渲染后世界坐标 bbox 的 z_min 必须等于 `objects.json`
  中 `bbox_cm.min[2]`（容差 0.5 cm），两场景各 6 个物体均通过。QA 与物理用的是尺寸/几何，
  不受该渲染偏移影响。
- 场景/相机为固定 POC 构图；如更换物体尺寸，重跑 01→04→02→03→05 即可。

---

## 10. 一键跳转

- 题目预览：[`docs/QA_preview.md`](docs/QA_preview.md)
- 渲染拼图：[`docs/renders/kitchen_001_views.png`](docs/renders/kitchen_001_views.png)、
  [`docs/renders/warehouse_001_views.png`](docs/renders/warehouse_001_views.png)
- 合并 QA：[`out/qa_all.jsonl`](out/qa_all.jsonl)
- 产物清单：[`docs/artifact_manifest.json`](docs/artifact_manifest.json)
- **Qwen3-VL 基线报告**：[`report/VLM_BASELINE.html`](report/VLM_BASELINE.html)（推荐，自包含）·
  [`report/VLM_BASELINE.md`](report/VLM_BASELINE.md) ·
  [`report/vlm_summary.json`](report/vlm_summary.json)
