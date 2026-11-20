# Stage 2.1 真实失败轨迹分析

日期：2026-11-20
范围：仅分析已有的 6 Bug × A/B/C/D 正式实验，不使用 Gold Patch 做在线归因，也不启动新的修复实验。

## 1. 分析材料

主要材料：

- `results/repair/stage2_per_bug.csv`
- `results/repair/stage2_retrieval.csv`
- `results/repair/final_r2/`
- `results/repair/final_r3/`
- `results/repair/final_r3c/`
- `results/repair/final_r3d/`
- 各 arm 的 `patch.diff`、`result.json`、`repair.json`、`tests_*.log`、`codex_events.jsonl` 与 `retrieval*.json`

工具用的测试 id（F2P/P2P）只用于离线评测和失败提取。在线归因输入仅为补丁状态、实际修改路径、测试日志、初次检索证据和 P2P 结果；没有读取 Gold 文件路径或 Gold Patch。

## 2. `sphinx-doc__sphinx-9229`

### 2.1 事实重建

base commit 为 `876fa81e0a038cda466925b85ccf6c5452e0f685`。F2P 为 `tests/test_ext_autodoc_autoclass.py::test_class_alias_having_doccomment`，P2P 共 13 项。

| 组 | 首轮实际修改 | Codex / F2P | 首轮旧归因 | 第二轮动作与结果 |
|---|---|---|---|---|
| A | 31 个 `.tmp_repro/*` 文件；25039-byte diff；无 `sphinx/` 源码 | 600.56 s 超时；F2P 0/1 | PATCH_ERROR 0.72 | 仅重修；仍失败 |
| B | `_pytest_tmp/*`、`_scratchdoc/*` 和根目录 `sample_file.py`、`sample2.py`；46736 bytes | 600.50 s 超时；F2P 0/1 | PATCH_ERROR 0.72 | 仅重修；仍失败 |
| C | 13 个 `_tmp_proj/*`、`_tmp_out*/*` 文件；10131 bytes；无 `sphinx/` 源码 | 600.62 s 超时；F2P 0/1 | PATCH_ERROR 0.72 | 固定二次检索；第二轮改到 `sphinx/ext/autodoc/__init__.py`，F2P 1/1，补丁测试通过，但 Codex 仍超时 |
| D | 空补丁，`patch_bytes=0` | 600.57 s 超时；F2P 0/1 | UNKNOWN 0.35 | 只重修；第二轮仍只有 `_tmp_*` 文件，失败 |

四组首轮均没有 P2P 回归。测试日志包含断言输出差异，例如期望的 alias 文档内容与实际输出不同，但没有可用的新 traceback 文件路径。

### 2.2 检索证据

- 初次 Recall@10 为 0；Gold 文件 `sphinx/ext/autodoc/__init__.py` 未进入初次 top-10。
- C 的二次检索 Recall@10 仍为 0，仅新增 `sphinx/cmd/build.py`，不是修复文件。
- 因此 C 的最终成功不能解释为“二次检索命中 Gold 文件”。它是“收到真实失败反馈、执行补充检索、再进行第二轮修复”的组合结果。

### 2.3 原归因错误

旧规则把 A/B/C 所有非空 diff 都当成源码修改，只输出“patch changed N source file(s)”。实际 A/C 是 scratch-only，B 的大部分修改也是 pytest/scratch 输出。D 的失败日志没有 traceback，但已有非空初始 IR 证据，旧规则要求“空补丁且没有证据或 traceback 在证据外”才能判检索缺口，最终落入 UNKNOWN。

这产生了直接行为错误：D 明明没有产生任何源码修改，却没有使用剩余的二次检索预算。

### 2.4 当前可支持的解释

本案例同时支持三个机制：

1. **没有实质性源码补丁**：模型把时间花在复现工程上，最终 patch 不修改产品源码。
2. **失败信息提供了方向但未提供文件路径**：断言显示 class alias 文档行为错误，提示了问题域，却不足以形成 unseen-trace 规则。
3. **再次尝试本身是混杂因素**：C 第二轮成功时，补充检索没有命中 Gold 文件，因此不能把成功单独归因于 IR。

## 3. `sympy__sympy-23262`

base commit 为 `fdc707f73a65a429935c01532cd3970d3355eab6`。Gold 文件为 `sympy/utilities/lambdify.py`，初次 Recall@10 与 MRR@10 均为 1。

### 3.1 事实重建

| 组 | 首轮实际修改 | F2P / P2P | 旧归因 | 第二轮 |
|---|---|---|---|---|
| A | `sympy/utilities/lambdify.py` | F2P 1/1；P2P 2 项回归 | PATCH_ERROR 0.72 | 重修，仍回归 |
| B | `lambdify.py`，并修改测试文件；评测时测试文件还原 | F2P 1/1；P2P 2 项回归 | PATCH_ERROR 0.72 | 重修，仍回归 |
| C | `lambdify.py` | F2P 1/1；P2P 2 项回归 | PATCH_ERROR 0.72 | 固定二次检索只重复已有 Gold 候选，仍回归 |
| D | `lambdify.py` | F2P 1/1；P2P 2 项回归 | PATCH_ERROR 0.72 | 仅重修，仍回归 |

回归测试是 `test_integral` 和 `test_double_integral`。错误为 `ModuleNotFoundError: No module named 'scipy'`，指向补丁引入的 eager import，而不是缺少 `lambdify.py` 检索证据。

### 3.2 判断

PATCH_ERROR 在这一案例上正确。初始检索已经命中正确文件；F2P 通过说明补丁已覆盖目标行为；两个 P2P 回归说明补丁副作用才是新失败。二次检索没有合理收益。

这也说明“F2P 通过但最终失败”必须被建模成实现缺陷或回归，不能因为最终 resolved=false 就判检索不足。

## 4. 新失败画像与决策规则

新实现位于 `scripts/repair/profile.py`、`scripts/repair/attribution.py` 和 `scripts/repair/control.py`。

### 4.1 失败画像

`FailureProfile` 记录：

- 补丁是否为空，实际修改、噪声输出、测试文件、实质源码修改；
- 修改与初始检索证据的交集；
- traceback 中的已提供/未提供文件；
- F2P 通过数、P2P 回归；
- 失败消息中的候选标识符；
- Codex 是否超时。

scratch-only 路径包括根目录 `.*`、`_*` 临时目录，常见的 `tmp/temp/out/build/dist`，以及测试临时目录和日志等输出。

### 4.2 四类归因

类别仍然只有 `RETRIEVAL_GAP`、`PATCH_ERROR`、`ENVIRONMENT_ERROR`、`UNKNOWN`。

优先级为：

1. 有实质源码修改且有 P2P 回归：PATCH_ERROR，高置信度；
2. 环境摘要匹配：ENVIRONMENT_ERROR；
3. 空补丁或 scratch-only，且有 F2P 失败：RETRIEVAL_GAP；
4. 只修改测试文件：PATCH_ERROR；
5. traceback 指向已修改文件：PATCH_ERROR；
6. traceback 指向未提供文件：RETRIEVAL_GAP；
7. 修改了实质源码但与初次证据不相交：低置信度 RETRIEVAL_GAP；
8. 修改与证据相交或其它可解释的实现失败：PATCH_ERROR；
9. 没有失败测试或可解释信号：UNKNOWN。

归因输出记录支持证据和置信度。`RETRIEVAL_GAP` 只表示证据更符合检索缺口；是否二检索由独立的 `decide_action` 结合剩余预算决定。

### 4.3 预算与动作

- 最大修复轮数已达到：STOP。
- 环境问题：DIAGNOSE，不消耗检索轮。
- 空补丁/scratch-only 且仍有检索预算：RETRIEVE，即使类别本身置信度不高。
- 高置信 RETRIEVAL_GAP：RETRIEVE。
- PATCH_ERROR：REVISE。
- 只改测试：REVISE。
- 低置信检索信号或 UNKNOWN：默认有界重修，除非工作树没有实质源码补丁。

这样，“类别判断”和“是否调用检索”没有硬编码成同一条件。

## 5. 开发集回放结果

真实轨迹回放仅用于校验新规则在开发样本上的行为，**不是独立验证，也不能据此宣称 D 的正式成功率提升**。

| Bug / 组 | 旧类别 | 新类别（置信度） | 新动作 |
|---|---|---|---|
| sphinx A | PATCH_ERROR 0.72 | RETRIEVAL_GAP 0.78 | RETRIEVE |
| sphinx B | PATCH_ERROR 0.72 | RETRIEVAL_GAP 0.62 | RETRIEVE |
| sphinx C | PATCH_ERROR 0.72 | RETRIEVAL_GAP 0.78 | RETRIEVE |
| sphinx D | UNKNOWN 0.35 | RETRIEVAL_GAP 0.85 | RETRIEVE |
| sympy A/B/C/D | PATCH_ERROR 0.72 | PATCH_ERROR 0.93 | REVISE |

这些结果已写入 `tests/test_repair_control.py` 的真实轨迹回放测试。规则在旧诊断集上修复了明显错误，但参数和优先级是在这 8 个样本上设计的，存在开发集过拟合风险。

## 6. 仍需验证的问题

- 空补丁并不总等于检索缺口；如果问题描述本身不清楚，二检索也可能无效。
- 实质源码修改与证据不相交可能是合理重构，低置信度规则需要在新样本上校准。
- Gold 文件未进 top-10 时，二次检索可能仍无法消除缺口；当前 C 在 sphinx 的成功就是混杂案例。
- 当前批次没有 E 组真实运行，不能区分 C 的收益到底来自补充检索还是单纯第二次尝试。
- 仍然没有足够的 `ENVIRONMENT_ERROR` 和 `UNKNOWN` 真实样本。
