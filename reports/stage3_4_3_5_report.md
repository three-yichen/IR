# Stage 3.4–3.5 自建案例与产品体验报告

## 范围

本轮基于 Stage 3.1–3.3 提交 `32d6be57789286cdd085a9d31c21c0610abe0da9`，完成：

- 3.4：自建 OrderFlow 演示仓库、真实三提交历史、F2P/P2P 测试、Gold Patch、独立评估资料。
- 3.5：用该案例真实跑通 CodeIR 检索与修复，并修复发现的真实产品问题。

未修改第二阶段冻结数据，未重写检索算法，未重跑 110 个 Arm，未开始 3.6、论文或 PPT。

## 3.4 案例

### 目录

```text
test_cases/codeir_orderflow_demo/
├── README.md
├── issue.md
├── repository/              <- 用户在 VS Code 中打开这个目录
│   ├── .git/
│   ├── src/orderflow/
│   ├── tests/
│   └── pyproject.toml
└── reference/
    ├── gold.patch
    ├── expected_results.json
    └── evaluation_notes.md
```

`repository/` 是独立 Git 仓库，`reference/` 在其外，不会进入 CodeIR 索引或 Codex 上下文。

### 业务与缺陷

OrderFlow 是小型 Python 电商订单与库存系统，分为 domain、services、repositories、api 四层。库存台账使用三个计数：

- `on_hand`：仓库中可售数量；
- `reserved`：仍留在仓库、已为订单保留的数量；
- `committed`：已随发货离开仓库的数量。

部分发货时，`StockLedger.ship` 将数量从 `reserved` 转入 `committed`。取消订单时，Base 版本通过
`InventoryService.release_reservation(order)` 按订单原始数量整体释放，导致：

- 已发货的 4 件被错误加回仓库；
- 仅应恢复 6 件，实际恢复 10 件；
- `on_hand` 从期望 46 变为 50。

缺陷不是单行语法错误，而是订单取消、发货统计、库存服务和库存台账之间的状态语义错误。

### 跨文件调用关系

```text
tests/conftest.py
  └─ OrderService.create_order
       └─ InventoryService.reserve_for → StockLedger.reserve
  └─ OrderService.pay
       └─ PaymentService.pay → PaymentGateway.capture
  └─ OrderService.dispatch
       └─ ShippingService.ship
            ├─ ShippingService.outstanding_quantities
            │    └─ ShippingService.shipped_quantities
            └─ InventoryService.commit_selection → StockLedger.ship
  └─ OrderService.cancel
       └─ InventoryService.release_reservation → StockLedger.release
```

涉及文件：

- `src/orderflow/services/order_service.py`
- `src/orderflow/services/inventory_service.py`
- `src/orderflow/services/stock.py`
- `src/orderflow/services/shipping_service.py`
- `src/orderflow/domain/models.py`
- `src/orderflow/domain/enums.py`
- `src/orderflow/api/handlers.py`
- `tests/conftest.py` 与测试文件

跨文件检索价值：只看 `OrderService.cancel` 可以怀疑“释放了什么”，但真正语义存在于
`ShippingService.outstanding_quantities` 与 `StockLedger.release` 之间；只看
`StockLedger.release` 又会误以为只是普通计数。正确的修复必须把“剩余待发数量”从发货服务带入库存释放路径。

### Git 历史

| 版本 | Commit | 内容 |
|---|---|---|
| v1.0 | `a35e1efc1e69c4abf62b79495e8df31753c915c4` | 初始订单、库存、支付、整单发货 |
| v1.1 | `1d34a3300b5087e86d4da0fb5a9973ae4cef6eab` | 加入部分发货与交付追踪，引入本次 Bug |
| v1.1.1 | `33317b4846f1ac854bf8298dc7083311945a0b7d` | 加入请求处理器与更多回归测试，Bug 保留 |

v1.0 的 `ShippingService.ship` 只支持整单发货；v1.1 改为接受数量映射。同名函数在不同版本中实现不同，
历史检索必须读取对应 Commit 的内容。HEAD 是存在 Bug 的版本，工作树干净。

### 测试体系

Base 结果（HEAD）：

```text
11 passed, 2 failed
```

FAIL_TO_PASS：

- `tests/test_cancellation.py::test_cancel_after_partial_dispatch_restores_only_unshipped_units`
- `tests/test_cancellation.py::test_cancel_after_partial_dispatch_twice_is_rejected`

PASS_TO_PASS 共 11 个，覆盖订单创建、支付、库存不足、整单发货后取消、未发货取消、支付失败、
部分发货、二次发货、超发拒绝、交付追踪和请求处理器。

Gold Patch：

- 在 `InventoryService` 增加 `release_outstanding`；
- `OrderService.cancel` 通过 `ShippingService.outstanding_quantities` 获取剩余待发数量；
- 只释放剩余数量；
- 不修改测试。

Gold 结果：

```text
13 passed, 0 failed
```

运行：

```bash
/home/three/ir-work/venvs/swerank/bin/python scripts/verify_orderflow_demo.py
```

结果：`PASS`。该脚本会在临时目录应用 `reference/gold.patch`，不改动案例仓库。

### 问题描述

`issue.md` 只描述客户观察到的库存异常、期望业务行为和需要检查的释放路径，没有出现文件名、
函数名、Gold Patch 或标准修复方法。

## 3.5 真实产品运行

### 项目与索引

CodeIR 识别案例项目为 Git 仓库：

- 分支 `main`；
- HEAD `33317b4846f1ac854bf8298dc7083311945a0b7d`；
- 工作树干净；
- 索引 ready，source files 21，Python files 19，functions 68，classes 21；
- Dense 使用 `SweRankEmbed-Small`，coverage 1.0。

### 实际检索结果

使用 `issue.md` 作为自然语言查询，D 策略 HEAD 检索：

文件级：

1. `src/orderflow/services/stock.py`
2. `src/orderflow/services/order_service.py`
3. `src/orderflow/services/shipping_service.py`
4. `src/orderflow/services/inventory_service.py`
5. `src/orderflow/domain/models.py`
6. `tests/test_cancellation.py`

函数级：

1. `StockLedger.ship`
2. `StockLedger.release`
3. `OrderService.cancel`
4. `OrderService.dispatch`
5. `StockLedger.return_committed`
6. `StockLedger`（类）
7. `ShippingService.ship`
8. `InventoryService.release_reservation`

说明：检索没有直接给 Gold 的 `outstanding_quantities` 路径，但准确覆盖了取消、释放、发货和库存四个关键层。
这正是跨文件理解所需要的证据组合。检索耗时约 1.6 秒，Dense 可用。

历史版本 v1.0 检索：

- scope commit 为 v1.0；
- `ShippingService` 中不存在部分发货逻辑；
- 返回的代码来自 v1.0，而不是 HEAD；
- 历史文件只读。

行号核验：`OrderService.cancel` 报 48，文件第 48 行正是 `def cancel`；`StockLedger.release` 报 33，
第 33 行正是 `def release`。

### 真实 Codex 修复

Task `06467267040d49839eaefa387c5874e8`：

- 策略 D，revision HEAD，隔离工作区；
- 1 轮完成，`repaired`；
- Codex 真实生成了两个文件的 Patch：
  - `src/orderflow/services/inventory_service.py`
  - `src/orderflow/services/order_service.py`
- Codex 的做法与 Gold 思路一致：让取消路径携带剩余待发数量，并只释放这些数量。

测试：

- 13 个测试全部通过；
- `strict_subset_verified=true`；
- 目标测试与回归测试都配置并通过。

时间：

- 总耗时 540.97 秒；
- 检索 1.817 秒；
- Codex 513.0 秒；
- 测试 2.05 秒；
- 检索次数 1。

Token：

- Input 665,949；
- Cached Input 615,943；
- Output 16,749；
- Total 682,698；
- `token_value_kind=exact`；
- missing/lower_bound 均为 0。

Patch 审阅与撤销：

- `/patch/file` 返回修改前后内容，before 不含 `outstanding`，after 包含；
- 真实应用成功，工作树出现修复；
- 安全撤销成功，工作树恢复 Base。

### SSE

事件历史从 `task.created` 到 `task.completed` 连续，seq 递增，无重复。事件包括检索完成、隔离工作区、
Codex 完成、测试完成和任务完成。界面只展示真实可观察事件，没有模型私有思维过程。

### 后端恢复

在客户端轮询期间停止并重启后端，客户端在约 18 秒窗口内恢复健康，未崩溃。

## 本轮修复的真实产品问题

### 1. Windows Codex 与 WSL 工作区

前序修复延续：Windows `codex.exe` 不再接收 WSL-only/UNC 工作目录，隔离工作区放在 Windows 可见路径。

### 2. 手动测试接口崩溃

真实运行发现 `POST /api/test/run`：

- 把字符串路径传给需要 `Path` 的测试函数；
- 日志目录不存在；
- 对 Commit revision 直接测试用户工作树，语义不正确。

修复：

- 统一为 `Path`；
- 创建测试日志目录；
- Commit revision 先创建隔离 snapshot 再运行；
- WORKTREE revision 在真实工作树运行。

新增回归测试，覆盖 WORKTREE 与 HEAD。

### 3. History 缺少策略、版本和运行统计

修复前历史修复任务只有 outcome，界面无法展示方法、revision、检索次数、轮数和耗时。

修复：

- 后端 `/api/history` 投影 `method`、`revision`、`commit`、`source_kind`、`retrieval_count`、`attempt_count`、`timing`；
- 前端 History 卡片展示策略、版本、检索次数、修复轮数、总耗时和 Token；
- Token 不完整时显示“未获取完整用量”，不显示 0。

新增自动化测试。

### 4. Repair 汇总缺少检索次数与轮数

Repair 顶部新增 Retrieval、Retrievals、Rounds 指标，并与 Codex、测试和总耗时并列。

### 5. 指标网格拥挤

原 CSS 固定三列；新增指标后会换行错位。改为自适应列，兼容深色和浅色主题。

### 6. 测试命令易用性

- 默认测试命令改为 `python -m pytest -q {targets} {regression}`；
- 输入框说明 `{targets}`、`{regression}` 占位符；
- Target/Regression 输入增加提示，说明一行一个选择器以及用于保守验证标签。

## 自动化验证

产品测试：

```text
13 passed
```

产品 + 检索 + Token + Git 回归：

```text
47 passed, 14 subtests passed
```

案例验证：

```text
commits: 3
clean worktree: True
base: 11 passed, 2 failed
gold: 13 passed, 0 failed
result: PASS
```

扩展：

- `npm run compile` 通过；
- VSIX 打包成功；
- 安装到 VS Code 1.104.1 成功。

## 尚未人工验证

- 在最终 VSIX 中人工点击搜索结果的只读虚拟文档跳转；
- 人工点击原生 Diff Editor；
- 人工观察完整 SSE 时间线动画；
- 在大型任意用户项目上执行完整修复；
- Dense 缺失故障注入的视觉降级。

自动化与 API 已覆盖对应后端行为，但这些图形交互没有宣称完成人工点击验收。

## 用户如何体验

打开：

`F:\IR\IR\test_cases\codeir_orderflow_demo\repository`

不要打开父目录。按案例 README 复制 `issue.md` 到 Search，使用 D 策略；Repair 中选择 D，
测试命令保持默认或填入 `python -m pytest -q`，目标测试与回归测试可从 README 复制。

## 结论

3.4 交付了可复现、可评估、版本隔离的自建案例；3.5 用真实 Codex 成功完成一次完整闭环，并修复了
手动测试接口、History 统计和 Repair 指标等真实产品问题。案例当前处于 Base 状态，用户可以亲自体验
检索、修复、Diff、应用与撤销。

