# OrderFlow 案例测试报告

## 环境

- Python 3.12.3
- pytest 9.2.0
- 无网络依赖，无外部支付或数据库

## Base（HEAD v1.1.1）

```text
11 passed, 2 failed in ~0.4s
```

失败测试：

```text
FAILED tests/test_cancellation.py::test_cancel_after_partial_dispatch_restores_only_unshipped_units
FAILED tests/test_cancellation.py::test_cancel_after_partial_dispatch_twice_is_rejected
```

核心失败断言：

```text
assert stock["on_hand"] == 46
assert 50 == 46
```

订单 10 件、已发 4 件、取消后应恢复 6 件；Base 恢复了全部 10 件。

## Gold

在临时目录应用 `reference/gold.patch`：

```text
13 passed, 0 failed in ~0.3s
```

## FAIL_TO_PASS

- `test_cancel_after_partial_dispatch_restores_only_unshipped_units`
- `test_cancel_after_partial_dispatch_twice_is_rejected`

## PASS_TO_PASS

- `test_create_order_reserves_stock`
- `test_pay_order_captures_payment`
- `test_insufficient_stock_is_rejected`
- `test_full_shipment_then_cancel_is_blocked`
- `test_cancel_unshipped_order_restores_reservation`
- `test_payment_failure_keeps_order_pending`
- `test_partial_dispatch_updates_order_and_stock`
- `test_second_dispatch_completes_outstanding_units`
- `test_dispatch_more_than_outstanding_is_rejected`
- `test_mark_delivered_tracks_shipment`
- `test_handler_creates_and_dispatches_order`

## 复现命令

```bash
cd test_cases/codeir_orderflow_demo/repository
python -m pytest -q
```

## 一键验证

```bash
python scripts/verify_orderflow_demo.py
```

输出应为：

```text
commits: 3
clean worktree: True
base: 11 passed, 2 failed
gold: 13 passed, 0 failed
result: PASS
```

## 隔离说明

`reference/` 位于目标仓库之外，不进入 Git、CodeIR 索引或 Codex 上下文。验证脚本只在临时副本中应用
Gold Patch，不会改动用户打开的案例工作树。

