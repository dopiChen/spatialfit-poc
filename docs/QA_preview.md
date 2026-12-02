# SpatialFit POC · 30 题 QA 预览

> 本文件由 `scripts/06_make_docs.py` 自动生成。**答案全部由 `spatialfit/geometry.py` 依据 `scene.json`/`objects.json` 中的物理尺寸推导**，并由 `scripts/05_evaluate.py` 独立复算校验。

总计 **30** 题：Fit 16 · Measure 8 · Consequence 6；每个场景 15 题（8 Fit + 4 Measure + 3 Consequence）。

Fit 分桶（全量）：正例 6 · 负例 6 · 临界 4。


## 场景 A · 厨房橱柜

三层净高 28 / 34 / 40 cm，净开口宽 76 cm（三层相同）。三视角渲染见 `docs/renders/kitchen_001_views.png`。


### Fit 适配（8）

| # | 问题 | 答案 | 难度 | 依据 |
|---|---|---|---|---|
| kitchen_q01 | 麦片盒能放进橱柜的第3层吗？ | **能** `positive` | easy | 最小余量 +10.0 cm（height）／高 +10.0 · 宽 +57.0 · 深 +30.0 |
| kitchen_q02 | 汤锅能放进橱柜的第2层吗？ | **能** `positive` | easy | 最小余量 +8.0 cm（height）／高 +8.0 · 宽 +48.0 · 深 +13.0 |
| kitchen_q03 | 汤锅能放进橱柜的第3层吗？ | **能** `positive` | easy | 最小余量 +13.0 cm（depth）／高 +14.0 · 宽 +48.0 · 深 +13.0 |
| kitchen_q04 | 保温壶能放进橱柜的第1层吗？ | **不能** `negative` | easy | 最小余量 -16.0 cm（height）／高 -16.0 · 宽 +65.0 · 深 +27.0 |
| kitchen_q05 | 保温壶能放进橱柜的第2层吗？ | **不能** `negative` | easy | 最小余量 -10.0 cm（height）／高 -10.0 · 宽 +65.0 · 深 +27.0 |
| kitchen_q06 | 空气炸锅能放进橱柜的第1层吗？ | **不能** `negative` | hard | 最小余量 -8.0 cm（height）／高 -8.0 · 宽 +44.0 · 深 +2.0 |
| kitchen_q07 | 案板能放进橱柜的第2层吗？ | **能** `critical` | hard | 最小余量 +2.0 cm（width）／高 +31.0 · 宽 +2.0 · 深 +10.0 |
| kitchen_q08 | 麦片盒能放进橱柜的第1层吗？ | **不能** `critical` | hard | 最小余量 -2.0 cm（height）／高 -2.0 · 宽 +57.0 · 深 +30.0 |

### Measure 测量（4）

| # | 问题 | 答案 | 难度 | 依据 |
|---|---|---|---|---|
| kitchen_q09 | 第2层的净高比麦片盒高多少厘米？ | **4 厘米** | easy | 34 cm − 30 cm = +4 cm |
| kitchen_q10 | 第3层的净高比保温壶矮多少厘米？ | **4 厘米** | easy | 40 cm − 44 cm = -4 cm |
| kitchen_q11 | 第2层开口比案板宽多少厘米？ | **2 厘米** | hard | 76 cm − 74 cm = +2 cm |
| kitchen_q12 | 第1层开口比汤锅宽多少厘米？ | **48 厘米** | easy | 76 cm − 28 cm = +48 cm |

### Consequence 后果（3）

| # | 问题 | 答案 | 难度 | 依据 |
|---|---|---|---|---|
| kitchen_q13 | 把空气炸锅放在橱柜左前方、距柜门约 20 厘米的地面上，左柜门还能完全打开吗？ | **不能** | hard | 柜门最大开启 28.5°（≥90° 才算完全打开） |
| kitchen_q14 | 把空气炸锅推到台面里侧、正对墙上的插座，会挡住插座吗？ | **会** | easy | 插座遮挡率 100%（≥50% 判为挡住） |
| kitchen_q15 | 把汤锅放在橱柜第2层最前沿、外沿悬出 6 厘米，汤锅会翻倒吗？ | **不会** | easy | 重心到支撑边缘余量 +6.5 cm（<0 判为翻倒） |

## 场景 B · 仓储货架

两层净高 32 / 45 cm，开口宽 100 cm，叉车入叉净空 12 cm。三视角渲染见 `docs/renders/warehouse_001_views.png`。


### Fit 适配（8）

| # | 问题 | 答案 | 难度 | 依据 |
|---|---|---|---|---|
| warehouse_q01 | 周转箱能放进货架的第2层吗？ | **能** `positive` | easy | 最小余量 +5.0 cm（depth）／高 +11.0 · 宽 +10.0 · 深 +5.0 |
| warehouse_q02 | 泡沫箱能放进货架的第1层吗？ | **能** `positive` | easy | 最小余量 +4.0 cm（height）／高 +4.0 · 宽 +30.0 · 深 +10.0 |
| warehouse_q03 | 泡沫箱能放进货架的第2层吗？ | **能** `positive` | easy | 最小余量 +10.0 cm（depth）／高 +17.0 · 宽 +30.0 · 深 +10.0 |
| warehouse_q04 | 纸箱能放进货架的第1层吗？ | **不能** `negative` | easy | 最小余量 -16.0 cm（height）／高 -16.0 · 宽 +40.0 · 深 +10.0 |
| warehouse_q05 | 圆柱桶能放进货架的第1层吗？ | **不能** `negative` | hard | 最小余量 -10.0 cm（height）／高 -10.0 · 宽 +42.0 · 深 +2.0 |
| warehouse_q06 | 长条周转箱能放进货架的第2层吗？ | **不能** `negative` | easy | 最小余量 -5.0 cm（width）／高 +23.0 · 宽 -5.0 · 深 +20.0 |
| warehouse_q07 | 圆柱桶能放进货架的第2层吗？ | **能** `critical` | hard | 最小余量 +2.0 cm（depth）／高 +3.0 · 宽 +42.0 · 深 +2.0 |
| warehouse_q08 | 托盘能放进货架的第1层吗？ | **不能** `critical` | multi-constraint | 最小余量 -20.0 cm（depth）／高 +2.0 · 宽 -10.0 · 深 -20.0 |

### Measure 测量（4）

| # | 问题 | 答案 | 难度 | 依据 |
|---|---|---|---|---|
| warehouse_q09 | 第2层的净高比纸箱矮多少厘米？ | **3 厘米** | easy | 45 cm − 48 cm = -3 cm |
| warehouse_q10 | 第2层的净高比圆柱桶高多少厘米？ | **3 厘米** | easy | 45 cm − 42 cm = +3 cm |
| warehouse_q11 | 第1层开口比托盘窄多少厘米？ | **10 厘米** | easy | 100 cm − 110 cm = -10 cm |
| warehouse_q12 | 第2层开口比周转箱宽多少厘米？ | **10 厘米** | easy | 100 cm − 90 cm = +10 cm |

### Consequence 后果（3）

| # | 问题 | 答案 | 难度 | 依据 |
|---|---|---|---|---|
| warehouse_q13 | 把泡沫箱放在货架第1层最前沿、外沿悬出 30 厘米，泡沫箱会翻倒吗？ | **会** | hard | 重心到支撑边缘余量 -1.0 cm（<0 判为翻倒） |
| warehouse_q14 | 圆柱桶放到货架第2层后，还能从上方伸手取出吗？ | **不能** | easy | 顶部剩余 3 cm，需要 10 cm |
| warehouse_q15 | 托盘要叉入货架第1层，叉车货叉厚 10 厘米，叉车能插进去吗？ | **能** | hard | 叉车间隙 12 cm，货叉厚 10 cm |
