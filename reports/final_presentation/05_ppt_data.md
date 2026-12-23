# PPT 数据与页面建议

本文件把已有证据压缩成可直接制作幻灯片的页面。每页只使用两个真实案例和冻结实验记录；数值来源见 [证据来源与复现命令](06_sources_and_reproduction.md) 及 `artifacts/evidence_manifest.csv`。

## 建议页序

| 页 | 标题 | 主要视觉 | 真实结论 |
|---:|---|---|---|
| 1 | 从 Bug 到可验证补丁 | 两案例总览 | 同一检索与修复闭环，分别覆盖单轮成功和两轮修订 |
| 2 | 问题不是“找一行代码” | OrderFlow 业务图 | 部分发货后的库存状态横跨订单、发货、库存和台账 |
| 3 | Query 如何变成检索特征 | Query 特征表 | 两个 Query 都走 R3；Matplotlib 有 2 个精确锚点 |
| 4 | 六路检索与融合 | 流程 + 公式 | 各信号先排名，再用加权 RRF 融合 |
| 5 | OrderFlow 真实 Top-10 | 排名表 | `OrderService.cancel` 第 1，`InventoryService.release_reservation` 第 2 |
| 6 | 一个融合分怎样算出来 | 逐项算式 | 历史分、公式复算、审计复现值分列 |
| 7 | 调用链才是证据 | 调用图 | 取消调用链与发货统计链跨四个文件汇合 |
| 8 | Evidence Pack 与 Patch | 去重、Prompt、代码 diff | 10 函数、0 文件块、4 个重复文件块移除 |
| 9 | Matplotlib 的检索结果 | Top-10 + Dense 模式 | file-proxy Dense；大文件中的短函数可能 Dense 排名较后 |
| 10 | 为什么首轮没有源码 Patch | 两轮时间线 | 8 个 SVG、0 B Patch、空 Patch 官方结果 |
| 11 | 第二轮实际做了什么 | Prompt 增量 + 三文件链 | 同一初始证据，加入反馈，源码状态覆盖 Text/Agg/Cairo |
| 12 | 官方验证与证据边界 | F2P/P2P 与限制 | 7/7 F2P、89 P2P、0 回归；不预设单条候选因果 |
| 13 | 三组实验不能相加 | G1/G2/G3 对比 | 原 110 Arm、六案例复测、OrderFlow 六方案分别解释 |
| 14 | 冻结结论 | 指标卡与数据边界 | D+ 六案例新增 1；Matplotlib Token 与费用 missing |

## 1. 开篇：两个真实案例

流程数据：[presentation_flow.json](artifacts/presentation_flow.json)。

| 案例 | 输入 | 检索结果 | 修复轮次 | 最终验证 |
|---|---|---|---:|---|
| OrderFlow `d76d061531` | 订单 10 件、先发 4 件后取消 | 89 个函数中检索，函数 Top-1 为取消入口 | 1 | 配置测试 13/13 |
| Matplotlib `25775` | Text 增加 `get/set_antialiased` | 9789 个函数中检索，29 候选保留 12 | 2 | 官方 F2P 7/7、P2P 89、0 回归 |

讲稿要点：OrderFlow 展示检索、跨文件理解、补丁和首轮闭环；Matplotlib 展示首轮失败反馈怎样限制第二轮修改范围。

## 2. OrderFlow 问题与失败证据

业务模型：

```text
订单 10 件 → 已发 4 件 → committed=4
取消 → 只应释放未发 6 件 → on_hand=46
Base → 按原始订单 10 件释放 → on_hand=50
```

Base 失败日志的整理附件：[orderflow_base_failure.log](artifacts/orderflow_base_failure.log)。

```text
11 passed, 2 failed
assert 50 == 46
assert 40 == 38
```

可直接使用的代码切片：

```python
self.inventory.release_reservation(order)
```

```python
def release_reservation(self, order: Order) -> None:
    for line in order.lines:
        self.ledger.release(line.sku, line.quantity)
```

## 3. Query 特征

机器可读数据：[query_features.json](artifacts/query_features.json)。

| 特征 | OrderFlow | Matplotlib |
|---|---:|---:|
| 字符 | 395 | 716 |
| 词数 | 61 | 98 |
| 精确锚点 | 0 | 2 |
| 文件路径 | 0 | 0 |
| traceback | 否 | 否 |
| 路由 | R3 | R3 |
| BM25 / Dense 路由 | 0.5 / 0.5 | 0.5 / 0.5 |

OrderFlow 的业务词提供“取消、发货、库存、数量”语义；Matplotlib 的 `set_antialiased` 与 `GraphicsContext` 提供 API 锚点，但同名概念跨多个类与后端，仍不能只靠一个锚点定位。

## 4. 检索和融合流程

```mermaid
flowchart LR
  Q[Query 分析] --> R1[BM25]
  Q --> R2[Dense]
  Q --> R3[Symbol]
  Q --> R4[Path]
  Q --> R5[Graph]
  Q --> R6[Test]
  R1 --> F[加权 RRF k=60]
  R2 --> F
  R3 --> F
  R4 --> F
  R5 --> F
  R6 --> F
  F --> A[一致性重排]
  A --> E[Evidence Pack]
```

公式：

\[
S_0(c)=\sum_s\frac{w_s}{60+r_s(c)}
\]

\[
S(c)=S_0(c)\left(1+0.05\frac{a(c)}{6}\right)
\]

权重为 BM25 0.30、Dense 0.25、Symbol 0.20、Path 0.10、Graph 0.10、Test 0.02。

## 5. OrderFlow Top-10

历史排名表：[orderflow_functions_fusion_top10_historical.csv](artifacts/orderflow_functions_fusion_top10_historical.csv)。

| # | 函数 | BM25 | Dense | 历史融合分 |
|---:|---|---:|---:|---:|
| 1 | `OrderService.cancel` | 8.809453 (6) | 0.331688 (6) | 0.01545906 |
| 2 | `InventoryService.release_reservation` | 9.025843 (5) | 0.331106 (7) | 0.01475976 |
| 3 | `OrderService.create_order` | 7.859288 (8) | 0.193901 (31) | 0.01404886 |
| 4 | `InventoryService` | 7.703101 (9) | 0.392825 (1) | 0.01353892 |
| 5 | `InventoryService.reserve_for` | 4.729225 (24) | 0.269198 (17) | 0.01295105 |
| 6 | `OrderService` | 11.012717 (4) | 0.239977 (19) | 0.01279211 |
| 7 | `ShippingService.shipped_quantity` | 6.337244 (13) | 0.236085 (20) | 0.01264564 |
| 8 | `OrderService.pay` | 4.897630 (22) | 0.142090 (46) | 0.01260032 |
| 9 | `Order` | 7.154032 (10) | 0.338315 (5) | 0.01226166 |
| 10 | `OrderService.dispatch` | 0.919933 (54) | 0.232002 (21) | 0.01224954 |

文件级历史 Top-5 可另放一页：`order_service.py`、`inventory_service.py`、`shipping_service.py`、`models.py`、`stock.py`。机器表为 [orderflow_files_top10.csv](artifacts/orderflow_files_top10.csv)。

## 6. `OrderService.cancel` 的融合计算

| 信号 | 名次 | 分项 |
|---|---:|---:|
| BM25 | 6 | 0.30 / 66 = 0.0045454545 |
| Dense | 6 | 0.25 / 66 = 0.0037878788 |
| Symbol | 2 | 0.20 / 62 = 0.0032258065 |
| Path | 17 | 0.10 / 77 = 0.0012987013 |
| Graph | 1 | 0.10 / 61 = 0.0016393443 |
| Test | 5 | 0.02 / 65 = 0.0003076923 |

```text
S0 = 0.0148048777
a = 6 → S = S0 × 1.05 = 0.0155451215
coarse factor = 1.0018518519 → audit = 0.0155739088
historical persisted = 0.01545906
```

三个值必须保留不同标签。历史记录不足以唯一解释与公式值的微小差额。

## 7. 调用关系与跨文件证据

调用图：[call_graph_orderflow.md](artifacts/call_graph_orderflow.md)。

```mermaid
flowchart LR
  API[OrderHandler.cancel] --> C[OrderService.cancel]
  C --> IR[InventoryService.release_reservation]
  IR --> SL[StockLedger.release]
  D[OrderService.dispatch] --> S[ShippingService.ship]
  S --> O[ShippingService.outstanding_quantities]
  S --> IC[InventoryService.commit_selection]
  IC --> SH[StockLedger.ship]
```

检索价值在于把“取消”和“已发数量”两条链并置：取消入口调用整单释放，而发货链已有 `outstanding_quantities` 能提供剩余数量。

## 8. Evidence Pack 与 Patch

| 指标 | 值 |
|---|---:|
| 函数 | 10 |
| 文件正文块 | 0 |
| 估算 Token | 2204 |
| 预算 | 5000 |
| 去重文件块 | 4 |
| Prompt 字符 | 9170 |
| Patch | 1697 B / 37 行 |

实际 Patch 的核心变化：

```python
outstanding = (
    self.shipping.outstanding_quantities(order)
    if order.status == OrderStatus.PARTIALLY_SHIPPED and self.shipping is not None
    else None
)
self.inventory.release_reservation(order, outstanding)
```

```python
def release_reservation(
    self, order: Order, quantities: dict[str, int] | None = None
) -> None:
    if quantities is not None:
        for sku, quantity in quantities.items():
            self.ledger.release(sku, quantity)
        return
```

完整文件：[orderflow_patch.diff](artifacts/orderflow_patch.diff)。

## 9. Matplotlib 问题与 Base 失败

原始英文描述：

> [ENH]: Add get/set_antialiased to Text objects
>
> Currently, Text objects always retrieve their antialiasing state via the global rcParams["text.antialias"], unlike other artists for which this can be configured on a per-artist basis via set_antialiased (and read via set_antialiased).
>
> Should be relatively easy to implement, except that the slight fiddling needed with backends requires some understanding of backend code (I think we need to replace the access to rcParams["text.antialiased"] by going through the GraphicsContext state).

Base 结果：`9 failed, 92 passed, 8 skipped`。官方 F2P 为 7 项；额外 2 个 SVG 失败来自缺少 Inkscape，不在官方 test spec 内。Base 失败日志的整理附件为 [matplotlib_base_failure.log](artifacts/matplotlib_base_failure.log)。

```text
AttributeError: 'Text' object has no attribute '_antialiased'
AttributeError: 'Text' object has no property 'antialiased'
```

## 10. Matplotlib 检索与 Top-10

历史排名表：[matplotlib_functions_fusion_top10_historical.csv](artifacts/matplotlib_functions_fusion_top10_historical.csv)。

| # | 函数 | BM25 | Dense | 历史融合分 |
|---:|---|---:|---:|---:|
| 1 | `RendererCairo.draw_text` | 37.768889 (4) | 0.181443 (3004) | 0.00989787 |
| 2 | `GraphicsContextCairo.set_antialiased` | 40.449889 (1) | 0.183643 (2948) | 0.00871297 |
| 3 | `TextPath.__init__` | 34.828408 (7) | 0.305874 (513) | 0.00795030 |
| 4 | `Legend.__init__` | 25.816276 (33) | 0.157094 (3990) | 0.00770952 |
| 5 | `GraphicsContextBase.set_antialiased` | 37.937052 (3) | 0.176284 (3226) | 0.00759357 |
| 6 | `Text._preprocess_math` | 30.598448 (14) | 0.463272 (84) | 0.00673319 |
| 7 | `_get_backend_mod` | 39.179751 (2) | 0.137116 (5153) | 0.00672255 |
| 8 | `RendererCairo.get_text_width_height_descent` | 18.779214 (152) | 0.181643 (3001) | 0.00659088 |
| 9 | `switch_backend` | 33.182061 (9) | 0.123816 (5554) | 0.00649611 |
| 10 | `RendererPDFPSBase.get_text_width_height_descent` | 18.458619 (169) | 0.279306 (573) | 0.00639961 |

Matplotlib 的 Dense 是 `file_proxy`：`cos(q, v_file) - 0.0001 × (end_line - start_line)`。因此函数的 Dense 名次会受文件语义和大函数跨度影响。

## 11. Matplotlib 两轮时间线

```mermaid
flowchart TD
  R[初始检索 9.84 s] --> E[29 候选 → 12 保留]
  E --> A1[第一轮 601.42 s]
  A1 --> X[timeout_without_patch]
  X --> SVG[8 个 SVG; 0 B source patch]
  SVG --> F[RETRIEVAL_GAP 0.62]
  F --> D[REVISE_PATCH; should_retrieve=false]
  D --> A2[第二轮 601.05 s]
  E --> A2
  A2 --> P[timeout_with_patch]
  P --> W[三文件 workspace 源码修改]
  W --> O[官方 7/7 F2P; 89 P2P; 0 回归]
```

第一轮没有源码 Patch；第二轮使用同一份 `initial/retrieval_d_plus.json`，没有补充检索。

## 12. Matplotlib 修改前与修改后

持久化 Patch：[matplotlib_attempt2_persisted.patch.diff](artifacts/matplotlib_attempt2_persisted.patch.diff)。三文件 workspace diff：[matplotlib_workspace_source.diff](artifacts/matplotlib_workspace_source.diff)。

`text.py`：

```python
# 修改前
self._antialiased  # 不存在

# 修改后
self.set_antialiased(mpl.rcParams['text.antialiased'])

def get_antialiased(self):
    return self._antialiased

def set_antialiased(self, antialiased):
    self._antialiased = antialiased
    self.stale = True

gc.set_antialiased(self.get_antialiased())
```

`backend_agg.py`：

```python
- font.draw_glyphs_to_bitmap(antialiased=mpl.rcParams['text.antialiased'])
+ font.draw_glyphs_to_bitmap(antialiased=gc.get_antialiased())
```

`backend_cairo.py`：

```python
- cairo.ANTIALIAS_DEFAULT if mpl.rcParams["text.antialiased"]
+ cairo.ANTIALIAS_DEFAULT if gc.get_antialiased()

def set_antialiased(self, b):
+   super().set_antialiased(b)
    self.ctx.set_antialias(
        cairo.ANTIALIAS_DEFAULT if b else cairo.ANTIALIAS_NONE)
```

展示时必须说明：落盘 Patch 两文件，官方评测同时使用三文件 workspace。

## 13. 三组实验分开讲

| 实验 | 样本 | 结果 | 可解释范围 |
|---|---|---|---|
| G1 原 110 Arm | 22 案例 × A/B/C/D/E | 原始 70/110，修正 75/110，最终 78/110 | 原冻结矩阵 |
| G2 D+ 六案例 | 原 D 失败的 6 案例 | 最终 1/6，首轮 0/6 | 只说明这 6 个案例 |
| G3 OrderFlow 六方案 | 同一案例 × A/B/C/D/E/D+ | 六方案均 13/13 | 只说明该自建案例 |

OrderFlow 六方案可展示：

| 方案 | 总耗时 | Patch B | 总 Token | USD |
|---|---:|---:|---:|---:|
| A | 569.71 s | 1936 | 568561 | $0.50360875 |
| B | 638.34 s | 1857 | 373303 | $0.41756450 |
| C | 460.32 s | 1823 | 686880 | $0.60988675 |
| D | 481.05 s | 1843 | 530591 | **$0.40272425** |
| E | 429.80 s | 2039 | 468242 | $0.45136050 |
| D+ | **408.29 s** | **1697** | 499019 | $0.46811875 |

这张表可说明本案例的观测差异，不能解释为总体算法排名。

## 14. 收束页

可展示的四点：

1. Query 特征决定是否先验偏重词法或语义；两个案例实际都走 R3。
2. 六路独立排名再用 RRF 融合，原始分不直接跨尺度相加。
3. 跨文件调用关系把“命中函数”变成可解释的修复路径。
4. 测试反馈与轮次决策必须按真实日志展示；缺失 Usage 保持 `missing`。

不能展示的四点：

- 不能把 D+ 六案例新增 1 个成功外推为完整 22 案例成功率。
- 不能把 OrderFlow 六方案全部成功当作总体成功率。
- 不能把 Matplotlib 的成功归因给某一检索候选。
- 不能把 Evidence Pack 的 Token 代理写成 API 计费 Token。
