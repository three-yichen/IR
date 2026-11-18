# 第一阶段 Git 版本一致性审计

日期：2026-11-18。目标：验证 Version Scope 重建的代码快照是否等于真实 Git Commit，并在不一致处修复。Gold patch、Gold 路径和 issue 文本都没有进入快照构建；qrels 只在离线覆盖率统计里使用。

## 1. 结论

| 指标 | 旧实现（archive 推断） | 新实现（Git tree + blob 匹配） |
|---|---:|---:|
| 已验证快照 | 0 / 79（无 Git 对照） | **79 / 79** |
| 文件被逐一比对 | 无 | **67,385** |
| 内容一致率 | 未定义（无法验证） | **1.000**（67,385 / 67,385） |
| 快照完整率（逐快照平均） | 0.974（1,735 个应索引文件缺失） | **1.000** |
| 路径不在目标 Commit 的文件 | **6,876 / 72,526 = 9.48%** | 0 |
| 路径在 Commit 但内容错误 | **5,852 / 72,526 = 8.07%** | 0 |
| Gold 路径覆盖率 | 1.000（91/91） | 1.000（91/91） |

旧实现的“100% Gold 路径覆盖率”成立，但它对应的文件里有 17.6% 是路径不存在或内容错误的版本；覆盖率不等于内容正确率。新实现同时满足覆盖率与内容一致。

## 2. 旧实现错在哪里（实测，79 个 Commit）

旧逻辑用 instance 创建时间作提交序代理，对每个路径取“不晚于 base commit 的最新归档版本”。实测结果与任务书列出的六类风险逐条对应：

1. **跨分支/未来版本混入**：6,876 个路径在目标 Commit 中根本不存在。例：astropy 13977 的 5250b244 中，_erfa 相关文件属于其他分支。
2. **目标 Commit 不存在的文件**：同上，占旧视图 9.48%。
3. **删除/重命名未处理**：删除的文件只要旧版本在归档里就会被保留，重命名后旧路径与新路径可能同时出现。
4. **同路径错误内容**：5,852 个文件路径存在于 Commit，但内容是另一个版本（8.07%）。
5. **缺失文件被当成完整快照**：1,735 个应索引文件不在旧视图里，旧实现只在覆盖告警里体现。
6. **Gold 泄漏**：无。构建只读 repo、base_commit、归档与 Git 对象；qrels 仅用于统计。

按仓库：

| 仓库 | 快照 | Commit 应索引文件 | 旧视图文件 | 路径不存在 | 内容错误 | 缺失 |
|---|---:|---:|---:|---:|---:|---:|
| astropy/astropy | 17 | 14,869 | 16,201 | 1,450 | 951 | 118 |
| django/django | 9 | 18,833 | 19,848 | 1,022 | 1,791 | 7 |
| matplotlib/matplotlib | 9 | 7,982 | 9,774 | 2,368 | 1,067 | 576 |
| mwaskom/seaborn | 1 | 142 | 142 | 0 | 0 | 0 |
| psf/requests | 1 | 69 | 69 | 0 | 6 | 0 |
| pydata/xarray | 8 | 1,159 | 1,251 | 92 | 270 | 0 |
| pylint-dev/pylint | 2 | 2,641 | 2,820 | 186 | 234 | 7 |
| pytest-dev/pytest | 8 | 1,666 | 1,721 | 115 | 459 | 60 |
| scikit-learn/scikit-learn | 8 | 5,901 | 7,022 | 1,121 | 651 | 0 |
| sphinx-doc/sphinx | 8 | 4,037 | 3,163 | 92 | 331 | 966 |
| sympy/sympy | 8 | 10,086 | 10,515 | 430 | 92 | 1 |
| **合计** | **79** | **67,385** | **72,526** | **6,876** | **5,852** | **1,735** |

单例对照（astropy 13977，base commit 5250b244）：旧视图 982 个文件，其中 87 个不在该 Commit、28 个内容错误；新视图 895 个文件，逐个 blob 哈希一致。

## 3. 验证方法

1. **获取真实提交树**：本地原本没有这些仓库的 Git 对象。scripts/gitify_mirrors.py 为 11 个仓库建立 bare 部分克隆，按 commit SHA 做 depth=1、blob:none 拉取，只传 commit 与 tree 对象。79 个 Commit 全部取到；psf/requests 单次 fetch 超时，但对象最终可用并通过验证。
2. **路径集合**：git ls-tree -r -z 得到真实文件集合；语料路径宇宙与之求交，得到“应索引文件”。语料本身是筛选后的 Python 子集，Commit 里的其余文件按设计不进入索引。
3. **内容比对**：把视图文件按 Git blob 规则算 sha1（blob 长度头 + 内容），与 ls-tree 的 blob sha 逐一比较。不依赖 checkout，也不需要逐文件下载内容。
4. **内容来源**：归档中能找到同 blob 的文件直接用归档文本（保留 dense 向量）；找不到的从 Git 取 blob 写入视图，标为无向量，并在响应里告警。
5. **只读安全**：所有 Git 读取设置 GIT_NO_LAZY_FETCH=1，缺失对象快速失败，不会在读路径时触发网络；只有显式的 blob 补齐允许惰性拉取。

## 4. 修复内容

- app/gitobjects.py（新增）：镜像定位、ls-tree、blob 读取、缺失检测。
- app/versions.py（重写关键路径，SCHEMA 2）：Git tree 优先；逐路径按 blob sha 匹配归档内容；无归档内容时标记为 blobs 并由 Git 补齐；不再用提交序代理决定“哪些文件属于该 Commit”；source 字段区分 git / archive，只有 git 计为已验证。
- app/index.py：视图路径来自 Git tree；无向量的 Git 补齐文件 doc_id 为空，BM25 照常参与，dense 排在其后；覆盖率与告警报告来源、路径数、内容匹配数与缺失数；archive 回退时明确告警“未与 Git 核对”。
- app/server.py、app/static/index.html：/api/repos 返回视图来源与规模，前端显示 source 与验证状态。
- 新增脚本：scripts/gitify_mirrors.py（可重入拉取）、scripts/verify_version_views.py（重建 + 逐文件核对 + CSV）、scripts/analysis/legacy_view_audit.py（复算旧实现并对照）。

## 5. 逐快照验证结果

明细见 results/eval/version_integrity.csv（每个 Commit 一行：Git 可用性、Commit 文件数、应索引文件数、视图文件数、内容匹配/不一致、缺失、额外、Gold 覆盖率、内容一致率、完整率、状态）与 results/eval/version_integrity.summary.json。

- 已验证：**79 个 Commit**（11 个仓库），67,385 个文件。
- 内容一致：67,385；不一致：0；缺失：0；额外：0。
- 无法验证：0。全部 base commit 都在本地镜像中存在。

## 6. 对检索的影响（22 条探索集，version 作用域）

| 方法 | 旧 R@10 | 新 R@10 | 旧 MRR@10 | 新 MRR@10 |
|---|---:|---:|---:|---:|
| A. BM25 | 0.697 | 0.697 | 0.412 | 0.428 |
| B. dense | 0.606 | 0.621 | 0.436 | 0.444 |
| C. fixed RRF | 0.776 | 0.776 | 0.545 | 0.528 |
| D. adaptive | 0.776 | 0.776 | 0.497 | 0.503 |
| E. protected | 0.901 | 0.901 | 0.558 | 0.542 |
| F. confidence | 0.776 | 0.776 | 0.544 | 0.527 |
| G. selective | 0.686 | 0.731 | 0.528 | 0.521 |

Gold 路径覆盖率仍为 1.000。R@10 基本持平（dense +1.5pp、selective +4.5pp），融合类 MRR 下降 1.7–1.8pp，属于候选池从“含错版本的大池”收缩到“精确池”后的正常波动；没有任何指标因为修复而需要保留错误文件才能维持。

全量 79 个快照（version 作用域）同样重跑完成：

| 方法 | 旧 R@10 | 新 R@10 | 旧 MRR@10 | 新 MRR@10 |
|---|---:|---:|---:|---:|
| A. BM25 | 0.606 | 0.612 | 0.384 | 0.404 |
| B. dense | 0.587 | 0.603 | 0.387 | 0.400 |
| C. fixed RRF | 0.754 | 0.779 | 0.487 | 0.490 |
| D. adaptive | 0.748 | 0.748 | 0.476 | 0.491 |
| E. protected | 0.814 | 0.814 | 0.493 | 0.493 |
| F. confidence | 0.754 | 0.779 | 0.482 | 0.496 |
| G. selective | 0.729 | 0.754 | 0.483 | 0.483 |

结果文件：results/eval/app_methods_79_git.jsonl 与同名 summary。旧结果（app_methods_79.jsonl）保留原样，供对照。

## 7. 局限与未验证范围

- 验证只覆盖 manifest 中的 79 个 Commit；语料的其余 repo+commit 快照没有逐一取树，也未验证。
- 语料只含筛选后的 Python 文件；Commit 中不在语料路径集合里的文件不参与索引，也不计入完整率。这是索引设计边界，不是缺失。
- 少数文件（各快照 0 到若干）在归档中找不到同 blob 内容，由 Git blob 补齐，内容正确但没有 dense 向量。
- archive 回退路径仍然保留（提交序代理），但只在没有 Git 可用时触发，且在所有响应中标为未验证；本轮 79 个快照都没有使用它。
- 镜像为浅克隆，不能做祖先关系查询（如 merge-base）；本轮的“属于该 Commit”只依赖 tree，不需要祖先关系。

## 8. 复现

    # 1. 拉取 79 个 base commit 的 tree（可重入，已存在则跳过）
    /home/three/ir-work/venvs/swerank/bin/python scripts/gitify_mirrors.py --output /home/three/ir-work/gitmirror/fetch_report.json

    # 2. 用 Git tree 重建全部视图并逐文件核对
    /home/three/ir-work/venvs/swerank/bin/python scripts/verify_version_views.py --rebuild --output results/eval/version_integrity.csv --summary results/eval/version_integrity.summary.json

    # 3. 复算旧实现的错误量（不修改视图）
    /home/three/ir-work/venvs/swerank/bin/python scripts/analysis/legacy_view_audit.py

    # 4. 用新视图重跑统一评测
    /home/three/ir-work/venvs/swerank/bin/python scripts/eval/evaluate_app_methods.py --qids results/adaptive/qids_version_22.json --scopes version --output results/eval/app_methods_22_git.jsonl --summary results/eval/app_methods_22_git.summary.json
