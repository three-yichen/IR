# 证据来源与复现命令

本目录是冻结成果的证据整理层。D+ 算法源码、配置、索引、历史任务与实验记录均不再修改。整理阶段没有调用 Codex、运行修复实验或重跑历史案例；使用冻结源码与既有索引新增了四类 Query 的纯检索复算附件 <code>orderflow_four_queries.json</code>，其身份单独标为“纯检索复现”。

## 1. 证据等级

| 等级 | 定义 | 报告中的例子 |
|---|---|---|
| 历史原始记录 | 运行时已落盘的 JSON、Prompt、Patch、日志、Usage 与决策 | OrderFlow `task.json`；Matplotlib 两轮 `run.json`、`result.json`、官方日志 |
| 已有证据快照 | 为展示整理而复制的原始输出；当前仓库可能不再保留其原路径 | 两个 Base 失败日志 |
| 冻结公式复算 | 从持久化名次、权重和源码公式静态计算，不执行检索 | 两张 `*_functions_fusion_top10_historical.csv` |
| 纯检索复现 | 用冻结源码、既有索引与模型资产重建排序；只读、不调用 Codex | `orderflow_four_queries.json`、`orderflow_audit.json`、`matplotlib_exact_rrf.json`、`matplotlib_rrf_audit.json` |
| 展示派生数据 | 从上述记录生成的页面表与摘要 | `presentation_flow.json`、`ppt_metrics.json`、本目录 CSV |

## 2. 冻结身份

### OrderFlow

| 项目 | 路径或值 |
|---|---|
| Job | `d76d061531bb402fbca2f16c574b849e` |
| WSL 原始目录 | `/home/three/.codeir/jobs/d76d061531bb402fbca2f16c574b849e` |
| Task JSON | `/home/three/.codeir/jobs/d76d061531bb402fbca2f16c574b849e/task.json` |
| 事件日志 | `/home/three/.codeir/events/task:d76d061531bb402fbca2f16c574b849e.jsonl` |
| Git commit | `33317b4846f1ac854bf8298dc7083311945a0b7d` |
| Index | `abbcdfeba7af842f-commit-33317b4846f1ac85` |
| 案例源码 | `test_cases/codeir_orderflow_demo/repository` |
| Gold Patch | `test_cases/codeir_orderflow_demo/reference/gold.patch` |

### Matplotlib

| 项目 | 路径或值 |
|---|---|
| QID | `matplotlib__matplotlib-25775` |
| Base commit | `26224d96066b5c60882296c551f54ca7732c0af0` |
| D+ Run Root | `results/repair/d_plus/dplus-20261217/runs/matplotlib__matplotlib-25775/S23-D+/` |
| 初始检索 | `initial/retrieval_d_plus.json` |
| 第一轮 | `attempts/attempt-1/` |
| 第二轮 | `attempts/attempt-2/` |
| 官方结果 | `attempts/attempt-2/official/result.json` |
| 官方日志 | `attempts/attempt-2/official/tests_official.log` |
| Test spec | `/home/three/ir-work/s23/gates/matplotlib__matplotlib-25775/test_spec.json` |
| Batch provenance | `results/repair/d_plus/dplus-20261217/provenance.json` |
| Batch config | `results/repair/d_plus/dplus-20261217/config.json` |

## 3. 方法源码

| 功能 | 源码 |
|---|---|
| BM25 与 tokenizer | `app/text.py` |
| 产品索引、版本与 Dense 缓存 | `codeir/indexing.py`、`codeir/gitrepo.py`、`codeir/workspace.py` |
| 产品 D+ 搜索与 Evidence Pack | `codeir/search.py`、`app/evidence.py` |
| 产品归因、决策、Codex 与 Patch 安全 | `codeir/repair.py`、`codeir/codex.py`、`codeir/patches.py`、`scripts/repair/attribution.py`、`scripts/repair/control.py` |
| 六路排序、RRF、重排、coarse prior | `scripts/s23/hybrid.py` |
| Dense 文件向量与函数 file-proxy | `scripts/s23/stage2_3_retrieval.py` |
| Evidence 预算与 Prompt 渲染 | `scripts/s23/render.py` |
| 失败反馈与补丁修订控制 | `scripts/repair/control.py`、`scripts/feedback/repair.py` |
| 官方 F2P/P2P 评测入口 | `scripts/s23/evaluate_patch_official.py` |

D+ 冻结源码指纹来自 `results/repair/d_plus/dplus-20261217/provenance.json`：

```text
config_sha256 = 6fcc0752dfc3bfac946ec341f4bb1084b3f62d011ea5553e1ea89a7aa86d9efd
code_git_sha = bb689e35a2fa754f6834f4b6f84cebc961364285
code_diff_sha256 = 2bd3724e84cca775611e0fdea729a7de8f253c22c1e57fc9f925f4da1fa1aa67
```

## 4. 展示附件与哈希

完整机器清单：[evidence_manifest.csv](artifacts/evidence_manifest.csv)。关键 SHA-256：

| 附件 | SHA-256 |
|---|---|
| OrderFlow Prompt | `1a571063c68a4d7ce6c1a7a2f41a5651a92bd850002cb0d085341e2bef1bd9e2` |
| OrderFlow Patch | `dabd7af4f43d4b2c94a9b60c1742b8bf4c5cdf1532b1612bb28fe35e51f62287` |
| Matplotlib Prompt 1 | `3daaea8d35298086e52ea2925d03d3a37f6cb38a67ad9c715616941c7eb1c1cd` |
| Matplotlib Prompt 2 | `cbf5dea700d3384102411b97fd333be283008a89cbb5010489272f33793280bd` |
| Matplotlib 持久化 Patch | `26461d81caa2980debf248dd1350b96f4394b498369670e8bb40947287d95bb0` |
| Matplotlib 三文件 workspace diff | `7e933c21e95a7864c2f0eeaf71af0771330550543678eaf0f1ad3765be5f116f` |
| Matplotlib `text.py` diff | `eb38f7bcb224289159b5881536ffbf8baff9c353cc045f45a4cc820bcb7e6644` |
| Matplotlib 官方日志 | `c6bcab2c96c4feccbd18dcf7da373a79a0a6c795ec64ae0b57679b957fc3a04b` |

实际 Prompt、Patch 与代码 diff：

- [OrderFlow Prompt](artifacts/orderflow_prompt.md)
- [OrderFlow Patch](artifacts/orderflow_patch.diff)
- [Matplotlib 第一轮 Prompt](artifacts/matplotlib_attempt1_prompt.md)
- [Matplotlib 第二轮 Prompt](artifacts/matplotlib_attempt2_prompt.md)
- [Matplotlib 第二轮持久化 Patch](artifacts/matplotlib_attempt2_persisted.patch.diff)
- [Matplotlib 三文件源码 diff](artifacts/matplotlib_workspace_source.diff)

## 5. 排名与计算附件

### OrderFlow

- 四类 Query 纯检索复算：[orderflow_four_queries.json](artifacts/orderflow_four_queries.json)
- 四类 Query 复算脚本：[reproduce_four_queries.py](artifacts/reproduce_four_queries.py)
- 历史函数融合表：[orderflow_functions_fusion_top10_historical.csv](artifacts/orderflow_functions_fusion_top10_historical.csv)
- 历史文件表：[orderflow_files_top10.csv](artifacts/orderflow_files_top10.csv)
- 检索 JSON：[orderflow_retrieval.json](artifacts/orderflow_retrieval.json)
- 冻结审计：[orderflow_audit.json](artifacts/orderflow_audit.json)
- Evidence Pack：[orderflow_evidence_pack.json](artifacts/orderflow_evidence_pack.json)
- 去重后交付条目：[evidence_pack_orderflow.csv](artifacts/evidence_pack_orderflow.csv)

### Matplotlib

- 历史函数融合表：[matplotlib_functions_fusion_top10_historical.csv](artifacts/matplotlib_functions_fusion_top10_historical.csv)
- 检索 JSON：[matplotlib_retrieval_d_plus.json](artifacts/matplotlib_retrieval_d_plus.json)
- 精确 Path 复算：[matplotlib_exact_rrf.json](artifacts/matplotlib_exact_rrf.json)
- 另一 Path 审计：[matplotlib_rrf_audit.json](artifacts/matplotlib_rrf_audit.json)
- Context Ledger 全表：[evidence_pack_matplotlib.csv](artifacts/evidence_pack_matplotlib.csv)
- 文件重建：[matplotlib_file_ranking_reconstruction.json](artifacts/matplotlib_file_ranking_reconstruction.json)

历史 JSON 中函数级 `ranks.path=null`，因此历史最终分与公式复算值存在小差异。两个 Matplotlib Path 审计口径也在报告里分别标为“精确复算”与“审计恢复”，不把审计值冒充历史日志值。

## 6. 测试与 Patch 证据

| 附件 | 内容 |
|---|---|
| [orderflow_base_failure.log](artifacts/orderflow_base_failure.log) | 已有证据快照；Base `11 passed, 2 failed`，包含 `50 == 46` 与 `40 == 38` |
| [orderflow_tests.log](artifacts/orderflow_tests.log) | 修复后 `13 passed` |
| [orderflow_tests.json](artifacts/orderflow_tests.json) | 测试状态、耗时和配置测试范围 |
| [orderflow_task.json](artifacts/orderflow_task.json) | 最终任务、轮次、Usage、费用和决策 |
| [matplotlib_base_failure.log](artifacts/matplotlib_base_failure.log) | 已有证据快照；Base `9 failed, 92 passed, 8 skipped` |
| [matplotlib_test_spec.json](artifacts/matplotlib_test_spec.json) | 7 项 F2P、89 项 P2P |
| [matplotlib_attempt1_official_result.json](artifacts/matplotlib_attempt1_official_result.json) | `empty-patch` |
| [matplotlib_attempt1_decision.json](artifacts/matplotlib_attempt1_decision.json) | `REVISE_PATCH`、`should_retrieve=false`、归因 0.62 |
| [matplotlib_official_result.json](artifacts/matplotlib_official_result.json) | F2P 7/7、P2P 89、0 回归、resolved=true |
| [matplotlib_tests_official.log](artifacts/matplotlib_tests_official.log) | 官方测试原始日志 |

两个 Base 失败日志是已有证据快照。当前仓库没有保留其原始路径，因此来源表明确标为“已有证据快照”；不能把快照的时间或路径猜测成新的历史事实。

## 7. 实验数据来源

### G1 原 110 Arm

- `results/stage2_final/stage2_final_pre_remediation_summary.json`
- `results/stage2_final/stage2_final_summary.json`
- `results/stage2_final/stage2_final_all_arms.csv`
- `results/stage2_final/stage2_final_three_layer_metrics.csv`
- `reports/stage2_final_audit.md`

G1 的 Token 状态为 `missing`，因为 160 个调用记录中有 71 个缺 Usage。逐方法 exact/missing 计数来自 `tokens.per_method`，只用于覆盖度说明。

### G2 D+ 六案例

- `results/repair/d_plus/summary/d_plus_summary.json`
- `results/repair/d_plus/summary/d_plus_cases.csv`
- `results/repair/d_plus/dplus-20261217/config.json`
- `results/repair/d_plus/dplus-20261217/provenance.json`
- `reports/d_plus_report.md`

G2 的六案例最终为 1/6、首轮 0/6；17/22 仅是按“原 D 的 16 个成功继续成立”构造的情景，不是完整 D+ 22 案例实验。

### G3 OrderFlow 六方案

- [orderflow_arms.csv](artifacts/orderflow_arms.csv)
- `test_cases/codeir_orderflow_demo/reference/expected_results.json`
- 各 Job 的 `task.json`、`patch.diff`、`tests.json` 与事件日志

六方案都通过同一配置的 13 项测试；它们只用于解释同一案例中的检索粒度、上下文、时间、Patch 和费用差异。

### 真实补充检索案例

- <code>results/stage2_3/experiments_main_frozen_v4/runs/django__django-14053/S23-D/</code>
- <code>attempts/attempt-1/decision.json</code>、<code>supplemental_query.md</code>、<code>supplemental/retrieval.json</code>、<code>retrieval_merged.json</code>
- <code>attempts/attempt-2/patch.diff</code>、<code>official/result.json</code>

这是原 S23-D（阈值 0.50）的真实补充检索成功案例，不是 D+ 六案例。目标函数在初始检索已排第 1，因此只能确认机制触发和最终官方 F2P 1/1，不能把成功归因于某个新增候选。

## 8. 只读复现命令

以下命令解析已有文件、计算哈希、复算已记录公式，或重新执行不调用 Codex 的纯检索。它们不会调用 Codex、不会修改算法，也不会运行历史测试。

### 8.1 核对附件哈希

```powershell
Import-Csv reports/final_presentation/artifacts/evidence_manifest.csv | Select-Object -First 10
Get-FileHash reports/final_presentation/artifacts/orderflow_prompt.md -Algorithm SHA256
Get-FileHash reports/final_presentation/artifacts/orderflow_patch.diff -Algorithm SHA256
Get-FileHash reports/final_presentation/artifacts/matplotlib_attempt2_persisted.patch.diff -Algorithm SHA256
Get-FileHash reports/final_presentation/artifacts/matplotlib_tests_official.log -Algorithm SHA256
```

### 8.2 解析 JSON 与 CSV

```powershell
@'
import csv, json
from pathlib import Path
root = Path('reports/final_presentation/artifacts')
for path in root.glob('*.json'):
    json.loads(path.read_text(encoding='utf-8'))
for path in root.glob('*.csv'):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        list(csv.DictReader(handle))
print('static evidence parse: OK')
'@ | python -
```

### 8.3 复算 RRF 公式

```powershell
@'
weights = {'bm25': .30, 'dense': .25, 'symbol': .20,
           'path': .10, 'graph': .10, 'test': .02}
ranks = {'bm25': 6, 'dense': 6, 'symbol': 2,
         'path': 17, 'graph': 1, 'test': 5}
base = sum(weights[name] / (60 + rank) for name, rank in ranks.items())
# 当前源码 Path 的键是文件路径，不进入 function_id 一致性计数。
agreement = 5
reranked = base * (1 + .05 * agreement / 6)
final_score = reranked * (1 + .15 / (60 + 2))
print(f'base={base:.10f}')
print(f'reranked={reranked:.10f}')
print(f'final={final_score:.10f}')
'@ | python -
```

期望分别输出 <code>base=0.0148048777</code>、<code>reranked=0.0154217476</code>、<code>final=0.0154590582</code>。

### 8.4 重算四类 Query 的纯检索附件

```bash
/home/three/ir-work/venvs/swerank/bin/python \
  /mnt/f/IR/IR/reports/final_presentation/artifacts/reproduce_four_queries.py
```

该脚本只读取冻结 OrderFlow 索引和模型，调用产品 <code>search(..., method="D+")</code> 与共享 <code>hybrid_rank()</code>，不调用 Codex、不运行测试。

### 8.5 只读查看历史审计脚本

```powershell
Get-Content reports/final_presentation/artifacts/audit_orderflow_v2.py
Get-Content reports/final_presentation/artifacts/audit_matplotlib_exact.py
Get-Content reports/final_presentation/artifacts/audit_matplotlib_files.py
Get-Content reports/final_presentation/artifacts/generate_ppt_tables.py
```

这些历史审计脚本包含各自的历史审计口径；查看即可，本手册不把它们的结果冒充当前产品执行值。执行任何纯检索脚本的结果都必须标为“纯检索复现”，并保持历史文件不变。

## 9. 禁止命令与原因

以下动作不属于本次证据整理：

```text
scripts.feedback.repair
scripts.s23.evaluate_patch_official
pytest
scripts.s23.stage2_3_retrieval（批量重跑历史检索）
任何新的 Codex 任务
```

执行它们会产生新补丁、测试结果或 API Usage，并改变“历史实验”与“当前复现”的边界。本报告完成时没有运行这些命令。

## 10. 已知证据边界

1. Matplotlib 两轮均缺 `turn.completed`，输入、缓存、输出、总 Token 与费用均为 `missing`。
2. Matplotlib 阶段耗时加和为 1394.66 s，`run.json` 汇总为 1473.38 s；差额 78.72 s 未分类。
3. G1 与 G2 均含 missing Usage，不能给出完整 Token 或费用总额。
4. OrderFlow 的 13 项是配置测试，`strict_subset_verified=false`，不是严格 SWE-bench F2P/P2P。
5. Matplotlib 持久化 Patch 为两文件，官方成功对应三文件 workspace；不能只展示两文件 Patch 后声称单独认证成功。
6. Matplotlib 首轮归因中的 `RETRIEVAL_GAP` 是系统记录；控制决策仍为 `REVISE_PATCH`、`should_retrieve=false`，没有发生补充检索。
7. 不能确认某个检索候选单独导致 Matplotlib 成功；证据只支持实际修改链和官方测试结果。
