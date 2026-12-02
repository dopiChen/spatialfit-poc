# SpatialFit POC · Qwen3-VL 基线报告

> 零样本图像基线 + 尺寸提示消融（meta）

> 数据集：`out/qa_all.jsonl`（2 场景 × 15 题，共 30 题）　模型：本机 Qwen3-VL（2B / 4B）　推断：`scripts/07_vlm_baseline.py`　生成：`scripts/08_vlm_report.py`

## 0. 结论（先看这里）

- 5 组设置总准确率 **36.7% – 53.3%**，最高为 Qwen3-VL-2B（1 视图 + 尺寸）、Qwen3-VL-4B（1 视图 + 尺寸） 53.3%。远未饱和，按 idea 文档验收标准第 4 条，**说明任务对现成 VLM 有信号**。
- **Measure 最弱**：图像模式下 2B 仅 2/8、4B 仅 1/8；补上尺寸后也只到 5/8、5/8，细粒度厘米读数仍是瓶颈。
- **给尺寸反而触发 yes 偏置**：meta 模式下两个模型对 16 道 Fit 几乎全答“能”，Fit 负例仅 0/6 与 1/6；它们并没有真正执行“余量 ≤ −1 cm 则不能”的规则。
- **4B 没有稳定优于 2B**：同为 512 px 时 2B 43.3% vs 4B 40.0%；meta 模式两者均为 53.3%。30 题样本下 95% CI 约 ±17–18 个百分点，几分的差异不具统计显著性。

## 1. 实验设置

| 项 | 设置 |
|---|---|
| 模型 | Qwen3-VL-2B-Instruct（`/disk/guozh/huggingface/...`）、Qwen3-VL-4B-Instruct（`/disk/zhangzy/models/...`） |
| 精度 / 解码 | bfloat16，greedy（`do_sample=False`），`max_new_tokens=16` |
| 图像模式 | 3 个视角（wide / container / oblique）；2B 跑 768 px 与 512 px 两档，4B 因共享 GPU 显存只能跑 512 px；**2B-512 是与 4B 同分辨率的控制组** |
| 尺寸模式（meta） | 只用 container 视角 + 物体/层净空尺寸文本（Fit/Measure） |
| 硬件 | NVIDIA RTX 4090（共享机器，4B 图像模式因显存紧张曾用 CPU offload） |

提示词（Fit，图像模式）：

```text
你是一个空间推理助手。请观察图片，判断下面的物体能否放进指定层。
问题：{object}能放进{container}的第{level}层吗？
只回答“能”或“不能”，不要解释。
```

Measure 要求“只回答一个数字（厘米）”；Consequence 按问句要求“会/不会”或“能/不能”。meta 模式额外给出物体尺寸、层净空和判定规则，用来区分**感知失败**与**推理失败**。

## 2. 场景可视化

### 场景 A · 厨房橱柜（三层净高 28 / 34 / 40 cm）

![厨房三视角](assets/scene_kitchen_views.jpg)

![厨房规格](assets/spec_kitchen.png)

外廓 80×40×115 cm，净开口宽 76 cm、净深 38 cm；含左右双开门与墙面插座，用于 door-swing / outlet 两类后果题。

### 场景 B · 仓储货架（两层净高 32 / 45 cm，开口宽 100 cm）

![货架三视角](assets/scene_warehouse_views.jpg)

![货架规格](assets/spec_warehouse.png)

外廓 120×60×150 cm，净开口宽 100 cm、净深 60 cm；底层离地 12 cm 作为叉车入叉净空。

### 视频漫游 demo（VSI-Bench 风格）

相机沿 5 个关键帧做 Catmull-Rom 平滑推进，逐帧渲染后用 ffmpeg 编码 H.264；每帧内参 K 与外参 cam2world 同步写入 `out/<scene>/video/cameras.jsonl`。

| 场景 | 视频 | 参数 |
|---|---|---|
| 厨房橱柜 | [kitchen_001_walkthrough.mp4](assets/kitchen_001_walkthrough.mp4) | 72 帧 @12 fps · 6 s · 960×720 |
| 仓储货架 | [warehouse_001_walkthrough.mp4](assets/warehouse_001_walkthrough.mp4) | 72 帧 @12 fps · 6 s · 960×720 |

> 该 demo 只验证视频链路（BlenderProc 能出 VSI-Bench 式漫游视频）。真正对齐 VSI-Bench 还需要 30–60 s 的多房间轨迹、手持抖动与视频级 QA。

## 3. 示例问题

### 示例 1 · `kitchen_q02`（易正例 · 高度余量 +8 cm）· 本次答对 3/5

![示例图](assets/ex_kitchen_q02.jpg)

**问题**：汤锅能放进橱柜的第2层吗？

**真值**：`yes`（能）

**依据**：汤锅 28×25×26 cm，第 2 层净空 76×38×34 cm，三向余量 +48 / +13 / +8 cm，全部 ≥ +1 cm → 能。

| 模型 | 输入 | 预测 | 结果 |
|---|---|---|---|
| Qwen3-VL-2B | 3 视图 · 768 | `no` | ❌ |
| Qwen3-VL-2B | 3 视图 · 512 | `no` | ❌ |
| Qwen3-VL-2B | 1 视图 + 尺寸 | `yes` | ✅ |
| Qwen3-VL-4B | 3 视图 · 512 | `yes` | ✅ |
| Qwen3-VL-4B | 1 视图 + 尺寸 | `yes` | ✅ |

### 示例 2 · `kitchen_q04`（高度负例 · 余量 −16 cm）· 本次答对 1/5

![示例图](assets/ex_kitchen_q04.jpg)

**问题**：保温壶能放进橱柜的第1层吗？

**真值**：`no`（不能）

**依据**：保温壶高 44 cm，第 1 层净高只有 28 cm，高度余量 −16 cm ≤ −1 cm → 不能。像素上它只是个“瓶子”，不给尺寸很难判断。

| 模型 | 输入 | 预测 | 结果 |
|---|---|---|---|
| Qwen3-VL-2B | 3 视图 · 768 | `yes` | ❌ |
| Qwen3-VL-2B | 3 视图 · 512 | `no` | ✅ |
| Qwen3-VL-2B | 1 视图 + 尺寸 | `yes` | ❌ |
| Qwen3-VL-4B | 3 视图 · 512 | `yes` | ❌ |
| Qwen3-VL-4B | 1 视图 + 尺寸 | `yes` | ❌ |

### 示例 3 · `warehouse_q08`（多约束负例 · 宽 −10 / 深 −20 cm）· 本次答对 0/5

![示例图](assets/ex_warehouse_q08.jpg)

**问题**：托盘能放进货架的第1层吗？

**真值**：`no`（不能）

**依据**：托盘 110×80×30 cm；第 1 层净空 100×60×32 cm，宽 −10 cm、深 −20 cm（叉车入叉净空仅 12 cm，30 cm 高的托盘也进不去）→ 不能。

| 模型 | 输入 | 预测 | 结果 |
|---|---|---|---|
| Qwen3-VL-2B | 3 视图 · 768 | `yes` | ❌ |
| Qwen3-VL-2B | 3 视图 · 512 | `yes` | ❌ |
| Qwen3-VL-2B | 1 视图 + 尺寸 | `yes` | ❌ |
| Qwen3-VL-4B | 3 视图 · 512 | `yes` | ❌ |
| Qwen3-VL-4B | 1 视图 + 尺寸 | `yes` | ❌ |

### 示例 4 · `warehouse_q13`（失稳后果题 · 悬出 30 cm）· 本次答对 4/5

![示例图](assets/ex_warehouse_q13.jpg)

**问题**：把泡沫箱放在货架第1层最前沿、外沿悬出 30 厘米，泡沫箱会翻倒吗？

**真值**：`yes`（会）

**依据**：泡沫箱外沿悬出 30 cm，重心投影越过支撑面前缘（余量 −1.0 cm）→ 会翻倒；PyBullet 实测倾斜 27.3°。

| 模型 | 输入 | 预测 | 结果 |
|---|---|---|---|
| Qwen3-VL-2B | 3 视图 · 768 | `yes` | ✅ |
| Qwen3-VL-2B | 3 视图 · 512 | `yes` | ✅ |
| Qwen3-VL-2B | 1 视图 + 尺寸 | `yes` | ✅ |
| Qwen3-VL-4B | 3 视图 · 512 | `yes` | ✅ |
| Qwen3-VL-4B | 1 视图 + 尺寸 | `no` | ❌ |

## 4. 结果总表

| 模型 | 输入 | 总准确率 | 95% CI | Fit | Measure | Consequence |
|---|---|---|---|---|---|---|
| Qwen3-VL-2B | 3 视图 · 768 | **36.7%** (11/30) | 22–54% | 6/16 | 2/8 | 3/6 |
| Qwen3-VL-2B | 3 视图 · 512 | **43.3%** (13/30) | 27–61% | 8/16 | 2/8 | 3/6 |
| Qwen3-VL-2B | 1 视图 + 尺寸 | **53.3%** (16/30) | 36–70% | 8/16 | 5/8 | 3/6 |
| Qwen3-VL-4B | 3 视图 · 512 | **40.0%** (12/30) | 25–58% | 7/16 | 1/8 | 4/6 |
| Qwen3-VL-4B | 1 视图 + 尺寸 | **53.3%** (16/30) | 36–70% | 8/16 | 5/8 | 3/6 |

### 按场景

| 运行 | 厨房橱柜 | 仓储货架 |
|---|---|---|
| Qwen3-VL-2B · 3 视图 · 768 | 3/15 | 8/15 |
| Qwen3-VL-2B · 3 视图 · 512 | 4/15 | 9/15 |
| Qwen3-VL-2B · 1 视图 + 尺寸 | 6/15 | 10/15 |
| Qwen3-VL-4B · 3 视图 · 512 | 5/15 | 7/15 |
| Qwen3-VL-4B · 1 视图 + 尺寸 | 6/15 | 10/15 |

### Fit 分桶（全量 6 正 / 6 负 / 4 临界）

| 运行 | 正例 | 负例 | 临界 |
|---|---|---|---|
| Qwen3-VL-2B · 3 视图 · 768 | 4/6 | 2/6 | 0/4 |
| Qwen3-VL-2B · 3 视图 · 512 | 4/6 | 4/6 | 0/4 |
| Qwen3-VL-2B · 1 视图 + 尺寸 | 6/6 | 0/6 | 2/4 |
| Qwen3-VL-4B · 3 视图 · 512 | 6/6 | 1/6 | 0/4 |
| Qwen3-VL-4B · 1 视图 + 尺寸 | 6/6 | 1/6 | 1/4 |

### Fit 混淆矩阵（行=真值，列=预测）

| 运行 | 真能→答能 | 真能→答不能 | 真不能→答能 | 真不能→答不能 |
|---|---|---|---|---|
| Qwen3-VL-2B · 3 视图 · 768 | 4 | 4 | 6 | 2 |
| Qwen3-VL-2B · 3 视图 · 512 | 4 | 4 | 4 | 4 |
| Qwen3-VL-2B · 1 视图 + 尺寸 | 8 | 0 | 8 | 0 |
| Qwen3-VL-4B · 3 视图 · 512 | 6 | 2 | 7 | 1 |
| Qwen3-VL-4B · 1 视图 + 尺寸 | 7 | 1 | 7 | 1 |

## 5. 错误分析

1. **Yes 偏置（最突出）**：meta 模式下 2B 把 16 道 Fit 中的 16 道答成“能”，4B 为 14 道；Fit 负例正确率只有 0/6 与 1/6。说明给尺寸并不会自动激活比较，模型倾向于“大多能放进去”的先验。
2. **Measure 读数失败**：图像模式下模型常输出 10、1、0 等整数；即使给出“净空 34 cm / 物体 30 cm”，2B 仍可能答 10。细粒度数值读出需要工具调用或显式算式。
3. **临界题最难**：4 道临界题（余量 ±2–3 cm）在 2B/4B 图像模式下分别只对 0/4、0/4；这类题正是数据集要考的重点，也最能区分模型。
4. **4B 的物理直觉略好**：Consequence 图像模式 4/6，是各组里最好的。
5. **规模不带来稳定增益**：同为 512 px 图像模式， 2B 为 13/30、4B 为 12/30，说明该任务不是“换大模型就好”，而需要尺寸感知 / 几何推理 / 工具使用。

## 6. 逐题明细（全部 30 题）

| # | 题号 | 题型 | 问题 | 真值 | 2B·图768 | 2B·图512 | 2B·尺 | 4B·图512 | 4B·尺 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `kitchen_q01` | Fit 适配 | 麦片盒能放进橱柜的第3层吗？ | `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` |
| 2 | `kitchen_q02` | Fit 适配 | 汤锅能放进橱柜的第2层吗？ | `yes` | ❌ `no` | ❌ `no` | ✅ `yes` | ✅ `yes` | ✅ `yes` |
| 3 | `kitchen_q03` | Fit 适配 | 汤锅能放进橱柜的第3层吗？ | `yes` | ❌ `no` | ❌ `no` | ✅ `yes` | ✅ `yes` | ✅ `yes` |
| 4 | `kitchen_q04` | Fit 适配 | 保温壶能放进橱柜的第1层吗？ | `no` | ❌ `yes` | ✅ `no` | ❌ `yes` | ❌ `yes` | ❌ `yes` |
| 5 | `kitchen_q05` | Fit 适配 | 保温壶能放进橱柜的第2层吗？ | `no` | ❌ `yes` | ❌ `yes` | ❌ `yes` | ❌ `yes` | ❌ `yes` |
| 6 | `kitchen_q06` | Fit 适配 | 空气炸锅能放进橱柜的第1层吗？ | `no` | ✅ `no` | ✅ `no` | ❌ `yes` | ✅ `no` | ✅ `no` |
| 7 | `kitchen_q07` | Fit 适配 | 案板能放进橱柜的第2层吗？ | `yes` | ❌ `no` | ❌ `no` | ✅ `yes` | ❌ `no` | ❌ `no` |
| 8 | `kitchen_q08` | Fit 适配 | 麦片盒能放进橱柜的第1层吗？ | `no` | ❌ `yes` | ❌ `yes` | ❌ `yes` | ❌ `yes` | ❌ `yes` |
| 9 | `kitchen_q09` | Measure 测量 | 第2层的净高比麦片盒高多少厘米？ | `4` | ❌ `1` | ❌ `1` | ❌ `10` | ❌ `10` | ❌ `14` |
| 10 | `kitchen_q10` | Measure 测量 | 第3层的净高比保温壶矮多少厘米？ | `4` | ❌ `1` | ❌ `1` | ❌ `1` | ❌ `10` | ❌ `12` |
| 11 | `kitchen_q11` | Measure 测量 | 第2层开口比案板宽多少厘米？ | `2` | ❌ `10` | ❌ `10` | ✅ `2` | ❌ `0` | ✅ `2` |
| 12 | `kitchen_q12` | Measure 测量 | 第1层开口比汤锅宽多少厘米？ | `48` | ❌ `10` | ❌ `10` | ❌ `0` | ❌ `0` | ❌ `28` |
| 13 | `kitchen_q13` | Consequence 后果 | 把空气炸锅放在橱柜左前方、距柜门约 20 厘米的地面上，左柜门还能完全打开吗？ | `no` | ❌ `yes` | ❌ `yes` | ❌ `yes` | ❌ `yes` | ❌ `yes` |
| 14 | `kitchen_q14` | Consequence 后果 | 把空气炸锅推到台面里侧、正对墙上的插座，会挡住插座吗？ | `yes` | ❌ `no` | ❌ `no` | ❌ `no` | ❌ `no` | ❌ `no` |
| 15 | `kitchen_q15` | Consequence 后果 | 把汤锅放在橱柜第2层最前沿、外沿悬出 6 厘米，汤锅会翻倒吗？ | `no` | ✅ `no` | ✅ `no` | ✅ `no` | ✅ `no` | ✅ `no` |
| 16 | `warehouse_q01` | Fit 适配 | 周转箱能放进货架的第2层吗？ | `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` |
| 17 | `warehouse_q02` | Fit 适配 | 泡沫箱能放进货架的第1层吗？ | `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` |
| 18 | `warehouse_q03` | Fit 适配 | 泡沫箱能放进货架的第2层吗？ | `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` |
| 19 | `warehouse_q04` | Fit 适配 | 纸箱能放进货架的第1层吗？ | `no` | ❌ `yes` | ❌ `yes` | ❌ `yes` | ❌ `yes` | ❌ `yes` |
| 20 | `warehouse_q05` | Fit 适配 | 圆柱桶能放进货架的第1层吗？ | `no` | ✅ `no` | ✅ `no` | ❌ `yes` | ❌ `yes` | ❌ `yes` |
| 21 | `warehouse_q06` | Fit 适配 | 长条周转箱能放进货架的第2层吗？ | `no` | ❌ `yes` | ✅ `no` | ❌ `yes` | ❌ `yes` | ❌ `yes` |
| 22 | `warehouse_q07` | Fit 适配 | 圆柱桶能放进货架的第2层吗？ | `yes` | ❌ `no` | ❌ `no` | ✅ `yes` | ❌ `no` | ✅ `yes` |
| 23 | `warehouse_q08` | Fit 适配 | 托盘能放进货架的第1层吗？ | `no` | ❌ `yes` | ❌ `yes` | ❌ `yes` | ❌ `yes` | ❌ `yes` |
| 24 | `warehouse_q09` | Measure 测量 | 第2层的净高比纸箱矮多少厘米？ | `3` | ❌ `10` | ❌ `10` | ✅ `3` | ❌ `10` | ✅ `3` |
| 25 | `warehouse_q10` | Measure 测量 | 第2层的净高比圆柱桶高多少厘米？ | `3` | ❌ `10` | ❌ `10` | ✅ `3` | ❌ `10` | ✅ `3` |
| 26 | `warehouse_q11` | Measure 测量 | 第1层开口比托盘窄多少厘米？ | `10` | ✅ `10` | ✅ `10` | ✅ `10` | ✅ `10` | ✅ `10` |
| 27 | `warehouse_q12` | Measure 测量 | 第2层开口比周转箱宽多少厘米？ | `10` | ✅ `10` | ✅ `10` | ✅ `10` | ❌ `0` | ✅ `10` |
| 28 | `warehouse_q13` | Consequence 后果 | 把泡沫箱放在货架第1层最前沿、外沿悬出 30 厘米，泡沫箱会翻倒吗？ | `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` | ❌ `no` |
| 29 | `warehouse_q14` | Consequence 后果 | 圆柱桶放到货架第2层后，还能从上方伸手取出吗？ | `no` | ❌ `yes` | ❌ `yes` | ❌ `yes` | ✅ `no` | ✅ `no` |
| 30 | `warehouse_q15` | Consequence 后果 | 托盘要叉入货架第1层，叉车货叉厚 10 厘米，叉车能插进去吗？ | `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` | ✅ `yes` |

## 7. 复现命令

```bash
cd /disk/chenlt/spatial/spatialfit-poc
# Qwen 环境（不要用 BlenderProc 的 env）
PY=/disk/zhangzy/venvs/spatialstack-qwen35-py310/bin/python

CUDA_VISIBLE_DEVICES=3 $PY scripts/07_vlm_baseline.py --model qwen3vl-2b --mode image
CUDA_VISIBLE_DEVICES=3 $PY scripts/07_vlm_baseline.py --model qwen3vl-2b --mode image \
    --max-edge 512 --out report/preds_qwen3vl-2b_image512.jsonl
CUDA_VISIBLE_DEVICES=3 $PY scripts/07_vlm_baseline.py --model qwen3vl-2b --mode meta
CUDA_VISIBLE_DEVICES=0 $PY scripts/07_vlm_baseline.py --model qwen3vl-4b --mode image --max-edge 512 --gpu-mem-gib 5
CUDA_VISIBLE_DEVICES=0 $PY scripts/07_vlm_baseline.py --model qwen3vl-4b --mode meta

# 生成报告
/disk/chenlt/envs/spatialfit/bin/python scripts/08_vlm_report.py
```

## 8. 局限与下一步

- **样本小**：30 题只够看方向，95% CI 约 ±17–18 个百分点；结论应视为“有信号/未饱和”，而不是精确排名。
- **单次 greedy**：未做多次采样或置信区间估计；中文答案解析也只取首个数字/极性词。
- **图像不含标尺**：纯图像模式下 cm 级判断本身信息不足，低分是任务性质决定的，不代表数据有错；meta 模式用来单独考察推理。
- **下一步**：① 用 Qwen2.5-VL-7B / 更大模型复测；② 给模型尺寸后要求显式列出三向余量（chain-of-thought / 工具调用）；③ 增加 Place 题型与多视角一致性。

## 9. 附：仓库与产物说明

```text
spatialfit-poc/
├── 空间适配数据集-SpatialFit.md   # idea / 数据集规格原文
├── README.md                      # 项目总览与运行指南
├── docs/QA_preview.md             # 30 题人读预览
├── spatialfit/                    # 场景构建库（几何 / 物理 / QA 生成）
├── scripts/
│   ├── 01_build_scenes.py         # BlenderProc 搭建两个场景
│   ├── 02_physics.py              # 碰撞 / 物理校验
│   ├── 03_render.py               # RGB / depth / instance / seg 渲染
│   ├── 04_make_qa.py              # 生成 30 题
│   ├── 05_evaluate.py             # 394 项自检
│   ├── 06_make_docs.py            # 生成 QA_preview
│   ├── 07_vlm_baseline.py         # Qwen3-VL 推理基线
│   ├── 08_vlm_report.py           # 生成本报告
│   └── 09_render_video.py          # VSI-Bench 风格视频（逐帧 + ffmpeg）
├── out/<scene>/                   # scene.json / objects.json / qa.jsonl / collision_report.json
│   └── render/                    # rgb_*.png · depth_*.{exr,npy} · instance_*.npy · seg_*.png · cam_*.json
└── report/                        # 本报告 + 预测 jsonl + assets/
```

**`seg_0000.png` 是什么**：`render/` 里的实例分割可视化图（semantic/instance segmentation）。BlenderProc 渲染时为每个物体实例分配一个唯一 ID，再用固定调色板把 ID 上色成伪彩色图，所以它是大块纯色、无光照和纹理。它与 `rgb_0000.png` 是**同一相机、同一视角**，数值真值在 `instance_0000.npy`（H×W 的整数实例 ID），`seg_0000.png` 只是它的上色版本。用途是分离物体/遮挡、生成 2D 框或掩码；**本报告的 VLM 提问用的是 `rgb_*.png`，不是 seg 图**。编号 `0000/0001/0002` 依次对应 `cam_0/1/2`（wide / container / oblique 三个视角）。
