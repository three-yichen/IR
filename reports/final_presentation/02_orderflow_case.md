# OrderFlow 完整案例分析：D+ 任务 d76d061531

## 1. 证据身份与结论

| 项目 | 真实值 |
|---|---|
| 任务 ID | **d76d061531bb402fbca2f16c574b849e** |
| 项目 | OrderFlow |
| 版本 | **v1.1.1** |
| Git 提交 | **33317b4846f1ac854bf8298dc7083311945a0b7d** |
| 提交标题 | v1.1.1: add request handlers and improve dispatch test coverage |
| 索引 | **abbcdfeba7af842f-commit-33317b4846f1ac85** |
| 索引范围 | 21 个文件、89 个函数 |
| 方法 | D+，函数级检索、Evidence Pack 去重、选择性补充检索 |
| 轮次 | 1 轮 |
| 结果 | 配置测试 13 passed，任务状态 completed / repaired |
| 决策 | COMPLETE，should_retrieve=false |

本案例是一条可以直接复核的闭环证据：部分发货后取消订单，Base 会把已发货数量也加回库存；检索首先定位 OrderService.cancel，随后沿调用关系找到 InventoryService.release_reservation，最终补丁把“未发数量”从发货服务带入库存释放路径。

持久化任务位于：

~~~text
\\wsl.localhost\Ubuntu\home\three\.codeir\jobs\d76d061531bb402fbca2f16c574b849e
~~~

任务事件位于：

~~~text
\\wsl.localhost\Ubuntu\home\three\.codeir\events\taskd76d061531bb402fbca2f16c574b849e.jsonl
~~~

## 2. 原始 Bug 描述与业务背景

原始 Query 保留如下：

> When an order is partially shipped and then cancelled, the system incorrectly restores the entire ordered quantity to inventory. For example, a customer orders 10 units and 4 units have already been shipped. Cancelling the order should release only the remaining 6 unshipped units, but the system restores all 10 units. Locate the relevant code responsible for this incorrect inventory behavior.

库存台账包含三个计数：

- on_hand：仍在仓库、可销售的数量；
- reserved：仍在仓库、已经为订单保留的数量；
- committed：已随发货离开仓库的数量。

订单 10 件、先发 4 件时，StockLedger.ship 将 4 件从 reserved 转入 committed。取消时只应释放剩余的 6 件。Base 的 OrderService.cancel 却直接调用 InventoryService.release_reservation(order)，后者遍历订单原始行数量并释放全部 10 件，导致已发货的 4 件也被错误加回 on_hand。

## 3. 具体错误代码

Base 的取消路径如下：

~~~python
def cancel(self, order_id: str, reason: str = "") -> Order:
    order = self.repository.get(order_id)
    if not order.is_cancellable():
        raise InvalidTransition(f"order {order.status.value} cannot be cancelled")
    self.inventory.release_reservation(order)
    order.status = OrderStatus.CANCELLED
    self.repository.save(order)
    if order.payment_status == PaymentStatus.CAPTURED:
        self.payments.refund(order)
    self.events.append(OrderEvent("order.cancelled", order.order_id, {"reason": reason}))
    return order
~~~

~~~python
def release_reservation(self, order: Order) -> None:
    for line in order.lines:
        self.ledger.release(line.sku, line.quantity)
~~~

order.lines 始终保存原始订单数量，因此取消路径没有区分“已发”和“未发”。

## 4. Base 失败测试、预期与实际行为

Base 结果为：

~~~text
11 passed, 2 failed
~~~

失败测试一是：

~~~python
def test_cancel_after_partial_dispatch_restores_only_unshipped_units(app):
    order = app.orders.create_order("cust-cancel", [app.line("KEYBOARD", 10)])
    app.orders.pay(order.order_id)
    app.orders.dispatch(order.order_id, {"KEYBOARD": 4})

    app.orders.cancel(order.order_id, "customer cancelled the remaining units")

    cancelled = app.repository.get(order.order_id)
    assert cancelled.status == OrderStatus.CANCELLED
    stock = app.stock("KEYBOARD")
    assert stock["committed"] == 4, "dispatched units stay with the customer"
    assert stock["reserved"] == 0, "no warehouse reservation may survive cancellation"
    assert stock["on_hand"] == 46, "only the six undispatched units return to stock"
    assert stock["available"] == 46
~~~

实际失败：

~~~text
>       assert stock["on_hand"] == 46, "only the six undispatched units return to stock"
E       AssertionError: only the six undispatched units return to stock
E       assert 50 == 46
~~~

预期 on_hand=46，实际为 50。差额正好是已经发货的 4 件。

失败测试二是：

~~~python
def test_cancel_after_partial_dispatch_twice_is_rejected(app):
    order = app.orders.create_order("cust-twice", [app.line("MOUSE", 6)])
    app.orders.pay(order.order_id)
    app.orders.dispatch(order.order_id, {"MOUSE": 2})
    app.orders.cancel(order.order_id)

    with pytest.raises(InvalidTransition):
        app.orders.cancel(order.order_id)
    assert app.stock("MOUSE")["on_hand"] == 38
~~~

实际失败为：

~~~text
E       assert 40 == 38
~~~

MOUSE 订单 6 件、先发 2 件，取消后应恢复 4 件；Base 恢复了全部 6 件。

Base 与 Gold 的复验说明见 [Stage 3.4–3.5 报告](../../reports/stage3_4_3_5_report.md)。Base 的 11 passed、2 failed 内容保存在整理附件 [orderflow_base_failure.log](artifacts/orderflow_base_failure.log)；修复后的 13/13 日志见 [orderflow_tests.log](artifacts/orderflow_tests.log)。前者是已有证据快照，后者是任务持久化日志，两者不能互换。

## 5. Query 分析与特征提取

| 特征 | 值 | 对检索的影响 |
|---|---:|---|
| 字符数 | 395 | 属于较长的业务描述 |
| 词数 | 61 | 足以形成订单、发货、取消、库存语义 |
| 反引号代码标识符 | 0 | 没有精确 API 锚点 |
| 明确文件路径 | 0 | 不能直接限定文件 |
| traceback | 否 | 没有异常栈文件 |
| 异常关键词 | 0 | 没有异常类型 |
| 精确锚点 | 0 | 不能走锚点优先路由 |
| 锚点密度 | 0.0 | 无精确路径密度 |
| 路由 | R3 | hedged-fusion |
| BM25 / Dense 路由权重 | 0.5 / 0.5 | 语义与词法平衡 |

路由原因原样记录为：

~~~text
mixed or weak evidence, keeping balanced fusion
(code_symbols=0, error_keywords=0, words=61)
~~~

分析过程可拆成五步：

1. 从自然语言中抽取 order、partially shipped、cancelled、inventory、quantity、release 等业务词；
2. 未发现路径、traceback、异常类型或反引号 API，无法先验限定目标文件；
3. 使用 BM25 捕获业务词和代码词的直接重合；
4. 使用 Dense 补充“取消时恢复库存”与实现语义的相似性；
5. 再由 Symbol、Path、Graph、Test 四路结构证据验证调用关系和测试覆盖。

## 6. BM25、Dense 与结构检索的真实计算

### 6.1 BM25

函数文档由路径、限定名、签名、docstring 和源码拼接。查询和文档使用相同 tokenizer，包含标识符、驼峰和下划线拆分。BM25 原始分为：

\[
S_{\mathrm{BM25}}=\sum_t \mathrm{idf}(t)
\frac{tf_t(k_1+1)}
{tf_t+k_1(1-b+b|D|/\mathrm{avgdl})}
\]

\[
\mathrm{idf}(t)=\log\left(1+\frac{N-df_t+0.5}{df_t+0.5}\right)
\]

冻结参数为 \(k_1=1.2\)、\(b=0.75\)。融合阶段只使用 BM25 名次，不把其原始分与 Dense 余弦分直接相加。

OrderService.cancel 的 BM25 原始分是 8.809453，在 BM25 信号中排名第 6。

### 6.2 Dense

OrderFlow 使用函数向量。Query 与候选函数向量均归一化，Dense 原始值为：

\[
S_{\mathrm{Dense}}=\cos(q,d_f)
\]

OrderService.cancel 的 Dense 原始分是 0.331688，Dense 名次为第 6。Top-10 中 Dense 原始分最高的是 InventoryService，为 0.392825；这说明 Dense 单独排序会把类和库存语义推到前面，却未必精确命中取消函数。

### 6.3 Symbol、Path、Graph、Test

| 信号 | 实际含义 | OrderService.cancel 的实际值 |
|---|---|---|
| Symbol | Query 与函数名、限定名、调用名的词项重合 | 9.0，第 2 名 |
| Path | Query 与完整路径、路径分段、basename 的重合 | 原始分 0.0；审计恢复函数级名次第 17 |
| Graph | 从 BM25/Symbol 种子沿调用和同文件关系扩展 1 跳 | 26.5，第 1 名 |
| Test | Query 与公开测试内容的词项重合形成测试种子；测试调用再传播到实现函数，单次贡献为 `1/(rank+10)` | OrderService.cancel 的实际值 0.174242，第 5 名 |

历史 JSON 对函数记录写入 ranks.path=null，但 path RRF 列表实际包含由文件展开到函数 ID 的候选。冻结审计恢复了函数级 Path 名次，因此报告把历史日志空值与审计恢复名次并列展示。

## 7. 权重、归一化与融合公式

六路检索的原始分尺度不同，因此没有做跨信号的数值归一化；每一路先独立排序，再用加权 Reciprocal Rank Fusion 统一名次尺度。

| 信号 | 权重 \(w_s\) |
|---|---:|
| BM25 | 0.30 |
| Dense | 0.25 |
| Symbol | 0.20 |
| Path | 0.10 |
| Graph | 0.10 |
| Test | 0.02 |
| RRF \(k\) | 60 |

基础融合：

\[
S_0(c)=\sum_{s}
\frac{w_s}{60+r_s(c)}
\]

六路一致性命中重排：

\[
S(c)=S_0(c)\left(1+0.05\frac{a(c)}{6}\right)
\]

其中 \(a(c)\) 是候选出现在多少个信号列表中。

OrderFlow 还使用 coarse file prior。冻结源码的目标公式为：

\[
S_{\mathrm{coarse}}(c)
=S(c)\left(1+\frac{0.15}{60+r_{\mathrm{file}}(c)}\right)
\]

冻结审计发现纯检索复现中的 coarse 元数据没有恢复出逐文件名次，代码走了缺省位置；本次审计的等效 coarse 因子为 1.0018518519。该实现边界会在下一节与历史持久化分并列说明。

## 8. 历史函数 Top-10：原始分、信号名次与融合分

“历史分”直接来自 [orderflow_retrieval.json](artifacts/orderflow_retrieval.json) 的 `functions[*].final_score`。Path 名次来自冻结审计 [orderflow_audit.json](artifacts/orderflow_audit.json)，因为历史记录本身写成了 null。机器可读的历史排名表为 [orderflow_functions_fusion_top10_historical.csv](artifacts/orderflow_functions_fusion_top10_historical.csv)，其中历史值、基础 RRF 复算值、审计实现复现值分栏保存；[orderflow_functions_top10.csv](artifacts/orderflow_functions_top10.csv) 则是按持久化 Evidence Pack 条目顺序生成的展示表，不是融合名次表。

| 排名 | 函数 | BM25 原始(名次) | Dense 原始(名次) | Symbol 名次 | Path 名次* | Graph 名次 | Test 名次 | 历史融合分 |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | OrderService.cancel | 8.809453 (6) | 0.331688 (6) | 2 | 17 | 1 | 5 | 0.01545906 |
| 2 | InventoryService.release_reservation | 9.025843 (5) | 0.331106 (7) | 3 | 10 | 17 | — | 0.01475976 |
| 3 | OrderService.create_order | 7.859288 (8) | 0.193901 (31) | 5 | 15 | 4 | 2 | 0.01404886 |
| 4 | InventoryService | 7.703101 (9) | 0.392825 (1) | 30 | 7 | 50 | — | 0.01353892 |
| 5 | InventoryService.reserve_for | 4.729225 (24) | 0.269198 (17) | 7 | 9 | 20 | — | 0.01295105 |
| 6 | OrderService | 11.012717 (4) | 0.239977 (19) | 34 | 13 | 40 | — | 0.01279211 |
| 7 | ShippingService.shipped_quantity | 6.337244 (13) | 0.236085 (20) | 4 | — | 8 | 11 | 0.01264564 |
| 8 | OrderService.pay | 4.897630 (22) | 0.142090 (46) | 10 | 16 | 3 | 9 | 0.01260032 |
| 9 | Order | 7.154032 (10) | 0.338315 (5) | 17 | — | 30 | — | 0.01226166 |
| 10 | OrderService.dispatch | 0.919933 (54) | 0.232002 (21) | 9 | 18 | 5 | 8 | 0.01224954 |

— 表示该候选没有进入该信号列表。* 表示审计恢复的函数级 Path 名次，不是历史 JSON 直接写出的值。

## 9. 历史文件级 Top-10

| 排名 | 文件 | 历史融合分 | BM25 名次 | Dense 名次 |
|---:|---|---:|---:|---:|
| 1 | src/orderflow/services/order_service.py | 0.01545906 | 4 | 9 |
| 2 | src/orderflow/services/inventory_service.py | 0.01475976 | 7 | 4 |
| 3 | src/orderflow/services/shipping_service.py | 0.01264564 | 2 | 5 |
| 4 | src/orderflow/domain/models.py | 0.01226166 | 3 | 12 |
| 5 | src/orderflow/services/stock.py | 0.01178642 | 13 | 6 |
| 6 | src/orderflow/api/handlers.py | 0.01143670 | 12 | 15 |
| 7 | src/orderflow/repositories/order_repository.py | 0.01117057 | 15 | 16 |
| 8 | tests/test_cancellation.py | 0.00942623 | 1 | 1 |
| 9 | tests/test_partial_shipping.py | 0.00895650 | 6 | 2 |
| 10 | tests/test_orderflow.py | 0.00874767 | 8 | 3 |

机器可读表：[orderflow_files_top10.csv](artifacts/orderflow_files_top10.csv)。

## 10. 代表候选的逐项融合计算

### 10.1 OrderService.cancel

六路 RRF 分项为：

\[
\begin{aligned}
\mathrm{BM25} &= \frac{0.30}{60+6}=0.0045454545\\
\mathrm{Dense} &= \frac{0.25}{60+6}=0.0037878788\\
\mathrm{Symbol} &= \frac{0.20}{60+2}=0.0032258065\\
\mathrm{Path} &= \frac{0.10}{60+17}=0.0012987013\\
\mathrm{Graph} &= \frac{0.10}{60+1}=0.0016393443\\
\mathrm{Test} &= \frac{0.02}{60+5}=0.0003076923
\end{aligned}
\]

求和：

\[
S_0=0.0148048777
\]

该候选在六路全部命中，\(a=6\)：

\[
S=0.0148048777\times(1+0.05\times6/6)
=0.0155451215
\]

审计加入冻结实现的 coarse 因子 1.0018518519：

\[
0.0155451215\times1.0018518519
=0.0155739088
\]

因此本候选必须并列展示三个不同口径：

| 口径 | 值 | 含义 |
|---|---:|---|
| 历史持久化分 | 0.01545906 | 实际任务 JSON 落盘值 |
| 基础 RRF + 一致性重排 | 0.0155451215 | 从已记录名次按公式直接复算 |
| 审计实现复现值 | 0.0155739088 | 加入冻结代码复现的 coarse 因子 |

历史分与基础公式复算相差 0.0000860615。已有记录不足以把差异唯一归因到浮点舍入、运行时候选变化或 coarse 实现，报告不补造解释。

### 10.2 InventoryService.release_reservation

该函数是取消路径的跨文件落点。其分项为：

\[
\begin{aligned}
\mathrm{BM25}&=\frac{0.30}{60+5}=0.0046153846\\
\mathrm{Dense}&=\frac{0.25}{60+7}=0.0037313433\\
\mathrm{Symbol}&=\frac{0.20}{60+3}=0.0031746032\\
\mathrm{Path}&=\frac{0.10}{60+10}=0.0014285714\\
\mathrm{Graph}&=\frac{0.10}{60+17}=0.0012987013
\end{aligned}
\]

\[
S_0=0.0142486038
\]

五路命中，\(a=5\)：

\[
S=0.0142486038\times(1+0.05\times5/6)
=0.0148697814\quad\text{(审计 coarse 前)}
\]

持久化历史分是 0.01475976。Top-2 的历史名次与公式复算结果一致，说明检索结论稳定，但历史最终分没有保存足够字段来消除微小实现差异。

## 11. 函数调用关系与跨文件证据

~~~mermaid
flowchart LR
  API[OrderHandler.cancel] --> OS[OrderService.cancel]
  OS --> IC[Order.is_cancellable]
  OS --> IR[InventoryService.release_reservation]
  IR --> SL[StockLedger.release]
  OS --> REP[OrderRepository.save]
  OS --> PAY[PaymentService.refund]

  API2[OrderHandler.dispatch] --> OD[OrderService.dispatch]
  OD --> SS[ShippingService.ship]
  SS --> OQ[ShippingService.outstanding_quantities]
  SS --> ICS[InventoryService.commit_selection]
  ICS --> SLS[StockLedger.ship]
~~~

修复路径实际变为：

~~~text
OrderService.cancel
  -> ShippingService.outstanding_quantities(order)  # 仅 PARTIALLY_SHIPPED
  -> InventoryService.release_reservation(order, outstanding)
  -> StockLedger.release(sku, quantity)
~~~

跨文件证据的意义是：

- OrderService.cancel 暴露错误调用：直接释放整单；
- InventoryService.release_reservation 暴露错误输入：只能接收 Order 原始行；
- ShippingService.outstanding_quantities 提供正确数量语义；
- StockLedger.release 证明最终库存增加的是传入数量。

调用图数据：[call_graph_orderflow.md](artifacts/call_graph_orderflow.md)。

## 12. 实际 Evidence Pack、去重与 Prompt

持久化 Evidence Pack：

| 指标 | 实际值 |
|---|---:|
| 函数证据条目 | 10 |
| 文件正文块 | 0 |
| Evidence Pack 估算 Token | 2204 |
| 预算 | 5000 |
| truncated | true |
| 被函数正文覆盖而去重的文件块 | 4 |
| Evidence Pack 字符串字符数 | 7936 |
| 完整 Prompt 字符数 | 9170 |
| 完整 Prompt 文件字节数 | 9171 |

Evidence Pack 的 10 条函数按融合名次依次是：1 `OrderService.cancel`、3 `OrderService.create_order`、8 `OrderService.pay`、10 `OrderService.dispatch`、7 `ShippingService.shipped_quantity`、2 `InventoryService.release_reservation`、5 `InventoryService.reserve_for`、4 `InventoryService`、6 `OrderService`、9 `Order`。这些是交付顺序与融合名次的对应关系；机器可读的交付顺序见 [evidence_pack_orderflow.csv](artifacts/evidence_pack_orderflow.csv)，融合排名见历史 Top-10 表。

去重前后的可核信息量如下：

| 口径 | 函数条目 | 文件正文块 | 字符/Token |
|---|---:|---:|---|
| 函数正文覆盖前 | 至少 10 个函数记录；另有 4 个文件块待去重 | 4 | 去重前精确总量 missing |
| 去重后 Evidence Pack | 10 | 0 | 7936 字符；2204 估算 Token |
| 完整执行 Prompt | 10 个函数 | 0 | 9170 字符 |

JSON 中的 files 数组有 10 个重复路径名，它们描述函数所在文件，不是 10 个文件正文块；evidence.files=[] 才是实际注入的文件正文。因此去重后实际是“10 个函数、0 个文件正文块”。

Evidence Pack 开头直接给出：

~~~text
# CodeIR evidence pack
Revision: HEAD (commit)
Commit: 33317b4846f1ac854bf8298dc7083311945a0b7d
Method: D+ · Selective adaptive

Only the following files and functions were retrieved from the selected revision.
## src/orderflow/services/order_service.py :: OrderService.cancel (lines 48-58)
~~~

完整文件：

- [orderflow_evidence_pack.json](artifacts/orderflow_evidence_pack.json)
- [orderflow_repro_result.json](artifacts/orderflow_repro_result.json)：纯检索复现输出；控制台前缀另存为 [orderflow_repro_console.txt](artifacts/orderflow_repro_console.txt)
- [orderflow_prompt.md](artifacts/orderflow_prompt.md)

Prompt 在证据后还包含执行约束：最小源码修改、不得修改测试、优先使用已给函数证据、480 秒软限制前保存补丁、600 秒硬限制。

## 13. 实际生成的 Patch

Patch 为 1697 B、37 行，修改两个源码文件。完整文件：[orderflow_patch.diff](artifacts/orderflow_patch.diff)。

### 13.1 修改前

~~~python
def release_reservation(self, order: Order) -> None:
    for line in order.lines:
        self.ledger.release(line.sku, line.quantity)
~~~

~~~python
self.inventory.release_reservation(order)
~~~

### 13.2 修改后

~~~python
def release_reservation(
    self, order: Order, quantities: dict[str, int] | None = None
) -> None:
    if quantities is not None:
        for sku, quantity in quantities.items():
            self.ledger.release(sku, quantity)
        return
    for line in order.lines:
        self.ledger.release(line.sku, line.quantity)
~~~

~~~python
outstanding = (
    self.shipping.outstanding_quantities(order)
    if order.status == OrderStatus.PARTIALLY_SHIPPED and self.shipping is not None
    else None
)
self.inventory.release_reservation(order, outstanding)
~~~

行为解释：

- PARTIALLY_SHIPPED 时，outstanding 只包含未发数量；
- 调用 release_reservation(order, outstanding) 后只释放该字典中的数量；
- 非部分发货时仍传入 None，保持整单释放逻辑。

Gold Patch 新增 InventoryService.release_outstanding()，D+ 选择扩展现有 release_reservation() 的可选参数。两者结构不同，但把“释放剩余未发数量”接入取消路径的行为等价。

Gold Patch 位于 [gold.patch](../../test_cases/codeir_orderflow_demo/reference/gold.patch)。

## 14. 轮次反馈、归因、置信度与决策

| 项目 | 第一轮 | 第二轮 |
|---|---|---|
| 是否执行 | 是 | 否，首轮已通过 |
| Codex 状态 | completed | N/A |
| 测试 | 13/13 passed | N/A |
| 测试反馈 | 无失败 | N/A |
| 决策 | COMPLETE | N/A |
| should_retrieve | false | N/A |
| 数值置信度 | 未持久化，记为 missing | N/A |
| 失败归因 | 成功任务无归因，记为 null | N/A |

决策依据原样为：

~~~json
{
  "action": "COMPLETE",
  "should_retrieve": false,
  "reason": "configured tests passed"
}
~~~

该测试使用默认配置选择器，strict_subset_verified=false。因此报告中只称“配置测试 13/13 通过”，不把它表述为完整 SWE-bench F2P/P2P 认证。

## 15. 最终测试结果、Token、时间与费用

测试日志：

~~~text
.............                                                            [100%]
13 passed in 0.42s
~~~

任务记录的测试进程耗时为 1.51 s。

| 指标 | 实际值 |
|---|---:|
| 检索耗时 | 0.187 s |
| Codex 耗时 | 396.59 s |
| 测试耗时 | 1.51 s |
| 总耗时 | 408.29 s |
| 输入 Token | 483121 |
| 缓存输入 Token | 434735 |
| 非缓存输入 Token | 48386 |
| 输出 Token | 15898 |
| 总 Token | 499019 |
| Token 状态 | exact |
| 费用 | $0.46811875 |

费用复算：

\[
48386\times2.5/10^6
+434735\times0.25/10^6
+15898\times15/10^6
=0.46811875
\]

整理附件：

- [orderflow_tests.json](artifacts/orderflow_tests.json)
- [orderflow_tests.log](artifacts/orderflow_tests.log)
- [orderflow_base_failure.log](artifacts/orderflow_base_failure.log)
- [orderflow_task.json](artifacts/orderflow_task.json)
- [ppt_metrics.json](artifacts/ppt_metrics.json)

## 16. 可展示的结论

1. Query 没有任何精确代码锚点，但业务语义足够明确，R3 将词法与语义证据平衡融合。
2. OrderService.cancel 在 BM25、Dense、Symbol、Graph 和 Test 五路进入前列，审计 Path 也命中，最终排名第 1。
3. 仅命中取消函数还不够；Top-2 的 release_reservation 与发货调用链共同解释了“为什么整单数量被释放”。
4. D+ 的函数 Evidence Pack 去除了 4 个重复文件正文块，最终只注入 10 个函数，估算 2204 Token。
5. 一轮补丁即通过 13 项配置测试；控制记录因此给出 `should_retrieve=false` 与 `COMPLETE`。
