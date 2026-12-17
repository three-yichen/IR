# S23-D+ 六案例定向复测

状态：**FROZEN / COMPLETE**。配置为 `d-plus-v1`，只复测原 D 最终失败的 6 个案例；原 110 Arm 与历史记录未改写。

## 结果

| 案例 | D 最终/首轮 | D+ 最终/首轮 | D 轮次/超时 | D+ 轮次/超时 |
|---|---|---|---|---|
| `matplotlib__matplotlib-25775` | F/F | S/F | 2/2 | 2/2 |
| `pydata__xarray-6992` | F/F | F/F | 2/0 | 2/1 |
| `django__django-16408` | F/F | F/F | 2/2 | 2/2 |
| `django__django-12851` | F/F | F/F | 2/0 | 2/0 |
| `sphinx-doc__sphinx-9128` | F/F | F/F | 2/0 | 2/1 |
| `sphinx-doc__sphinx-7501` | F/F | F/F | 2/2 | 2/2 |

D+ 在 6 个原失败案例中新增修复成功 **1** 个（`matplotlib-25775`，第二轮成功），首轮新增成功 **0** 个。独立实际结果是 **1/6 = 16.67%**。若仅作为情景假设，保留原 D 的 16 个成功，则潜在总体为 **17/22 = 77.27%**；这不是 D+ 完整 22 案例的独立实验。

复测于 2026-12-17 执行，冻结配置 SHA-256 为 `6fcc0752dfc3bfac946ec341f4bb1084b3f62d011ea5553e1ea89a7aa86d9efd`。6 个 Arm 的队列最终为 `FINISHED`。`xarray-6992` 第一轮补丁的首次容器调用因 D+ 名称中的 `+` 被 Docker 拒绝；该原始错误保留在 `infrastructure_attempts.json`，随后仅用已保存补丁重跑官方评测，未增加 Codex 调用。恢复评测最终仍为 F2P 0/12，官方结果记录 945 个 P2P 条目；首轮恢复日志同时显示导入阶段 `SyntaxError`，因此不能把 945 解释为全部 P2P 通过。

## Token、费用与时间

| 口径 | D | D+ |
|---|---:|---:|
| Token 状态 | missing | missing |
| exact / lower_bound / missing 调用 | 6 / 0 / 6 | 4 / 0 / 8 |
| 有完整 Usage 的案例 | 3/6 | 1/6 |
| 检索耗时 (s) | 104.03 | 76.98 |
| Codex 耗时 (s) | 6227.50 | 6387.16 |
| 测试耗时 (s) | 276.95 | 445.05 |
| 总耗时 (s) | 6718.20 | 7218.83 |

D 的 exact 调用小计（部分覆盖）：5040633 Token，$3.579740。D+ 的 exact 调用小计（部分覆盖）：3007215 Token，$2.010877。这些是小计，不能作为完整 6 案例总额。
由于两种方法都包含 `missing` Usage，不能声称 6 案例的精确 Token 或费用收益。下表只展示每个案例完整记录的 Token；包含 `missing` 的案例显示为 missing。

| 案例 | D input/cached/output/total | D+ input/cached/output/total | D 费用 | D+ 费用 |
|---|---|---|---:|---:|
| `matplotlib__matplotlib-25775` | missing | missing | missing | missing |
| `pydata__xarray-6992` | 1890549/1751233/33971/1924520 | missing | 1.30 | missing |
| `django__django-16408` | missing | missing | missing | missing |
| `django__django-12851` | 1817012/1634466/39600/1856612 | 817680/736032/19019/836699 | 1.46 | 0.67 |
| `sphinx-doc__sphinx-9128` | 1237060/1157409/22441/1259501 | missing | 0.83 | missing |
| `sphinx-doc__sphinx-7501` | missing | missing | missing | missing |

### 逐案例官方测试与耗时

| 案例 | D 首轮 | D 最终 | D+ 首轮 | D+ 最终 | D 检索/Codex/测试/总秒 | D+ 检索/Codex/测试/总秒 |
|---|---|---|---|---|---:|---:|
| `matplotlib__matplotlib-25775` | F2P 0/0; P2P ran 0; regressions 0 | F2P 0/0; P2P ran 0; regressions 0 | F2P 0/0; P2P ran 0; regressions 0 | F2P 7/7; P2P ran 89; regressions 0 | 21.49/1176.02/0.00/1267.28 | 9.84/1202.47/182.35/1473.38 |
| `pydata__xarray-6992` | F2P 0/12; P2P ran 945; regressions 0 | F2P 0/12; P2P ran 945; regressions 0 | F2P 0/12; P2P ran 945; regressions 945 | F2P 0/12; P2P ran 945; regressions 0 | 10.08/901.37/132.07/1044.72 | 11.30/1196.89/104.97/1264.51 |
| `django__django-16408` | F2P 0/0; P2P ran 0; regressions 0 | F2P 0/0; P2P ran 0; regressions 0 | F2P 0/0; P2P ran 0; regressions 0 | F2P 0/0; P2P ran 0; regressions 0 | 22.29/1225.56/0.00/1271.49 | 22.89/1202.72/0.00/1452.09 |
| `django__django-12851` | F2P 0/2; P2P ran 0; regressions 0 | F2P 0/2; P2P ran 0; regressions 0 | F2P 0/2; P2P ran 0; regressions 0 | F2P 0/2; P2P ran 43; regressions 42 | 12.55/910.53/48.92/981.49 | 10.73/569.64/56.85/675.03 |
| `sphinx-doc__sphinx-9128` | F2P 0/2; P2P ran 42; regressions 1 | F2P 1/2; P2P ran 42; regressions 1 | F2P 0/2; P2P ran 42; regressions 1 | F2P 0/2; P2P ran 42; regressions 1 | 7.63/853.01/95.96/958.33 | 12.70/1013.64/47.06/1080.95 |
| `sphinx-doc__sphinx-7501` | F2P 0/0; P2P ran 0; regressions 0 | F2P 0/0; P2P ran 0; regressions 0 | F2P 0/1; P2P ran 12; regressions 0 | F2P 0/1; P2P ran 12; regressions 0 | 29.99/1161.01/0.00/1194.89 | 9.52/1201.80/53.82/1272.87 |

### 两边 Usage 都完整的可比案例

| 案例 | D total Token / USD | D+ total Token / USD |
|---|---:|---:|
| `django__django-12851` | 1856612 / 1.458981 | 836699 / 0.673413 |

这些案例可作精确配对比较；它们不能外推为 6 案例总成本。
`django__django-12851` 的 D+ Token 变化 -54.93%，API 等价成本变化 -53.84%。

## 证据与失败归因

| 案例 | D 证据估计 Token/条目 | D+ 证据估计 Token/条目 | D 归因 | D+ 归因 | D+ 决策 |
|---|---:|---:|---|---|---|
| `matplotlib__matplotlib-25775` | 4968/12 | 4943/12 | RETRIEVAL_GAP | RETRIEVAL_GAP | REVISE_PATCH: patch-only retry; current evidence is retained; COMPLETE: official F2P and P2P passed |
| `pydata__xarray-6992` | 4942/13 | 4942/13 | PATCH_ERROR | PATCH_ERROR | REVISE_PATCH: relevant evidence is present; fix the previous patch; STOP: maximum repair attempts reached |
| `django__django-16408` | 4958/12 | 4940/11 | RETRIEVAL_GAP | RETRIEVAL_GAP | REVISE_PATCH: patch-only retry; current evidence is retained; STOP: maximum repair attempts reached |
| `django__django-12851` | 4983/13 | 4900/12 | PATCH_ERROR | PATCH_ERROR | REVISE_PATCH: relevant evidence is present; fix the previous patch; STOP: maximum repair attempts reached |
| `sphinx-doc__sphinx-9128` | 4983/11 | 4957/11 | PATCH_ERROR | PATCH_ERROR | REVISE_PATCH: relevant evidence is present; fix the previous patch; STOP: maximum repair attempts reached |
| `sphinx-doc__sphinx-7501` | 4996/14 | 4956/12 | UNKNOWN | PATCH_ERROR | REVISE_PATCH: relevant evidence is present; fix the previous patch; STOP: maximum repair attempts reached |

D+ 保留了初始函数检索，去掉了与函数正文重复的文件级代码，并在失败后优先使用精简测试反馈。高置信证据缺口才允许一次定向补充检索；本轮 6 个案例在第二轮的策略均为补丁修订，没有重复检索。
这些案例的 D+ 初始 Prompt 字符数并未下降，说明新增行为约束与现有约 5000 Token 的函数证据已接近预算上限；上下文去重收益不能由本组 Prompt 长度单独证明。

## 未解决

`xarray-6992` 仍为 F2P 0/12，且首轮恢复日志包含导入 `SyntaxError`；`django-16408`、`django-12851`、`sphinx-9128` 和 `sphinx-7501` 仍未修复。`matplotlib-25775` 两次调用都记录硬超时，但第二轮在终止前保存了可成功评测的补丁；`django-16408` 与 `sphinx-7501` 两次均超时且无补丁。D+ 只新增修复了 `matplotlib-25775`，且总耗时增加 500.63 秒（7.45%）。

## 原始证据

- D 历史记录：`results/repair/final_s23_r2/s23-r2-20261207-222944`
- D+ 冻结记录：`results/repair/d_plus/dplus-20261217`
- `provenance.json` 保留正式实验启动时的代码与配置指纹。实验后为恢复 `xarray-6992` 的官方评测，仅修正 Docker 容器名对 `+` 的归一化；原始 provenance 未被静默改写，恢复过程保存在逐次 `infrastructure_attempts.json`。
- 每次调用独立保存 Prompt、Patch、事件、Usage、官方测试结果与恢复历史。
