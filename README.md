# 面向软件缺陷修复的自适应代码检索与验证系统

本仓库在真实 SWE-bench Code Retrieval 数据上实现了 BM25、SweRank dense、LocAgent 结构检索、固定 RRF、route-v2 自适应路由和三种 training-free 新融合。检索实验使用 CPU，不训练检索模型；第二阶段另提供受预算约束的 Codex 修复与失败反馈实验闭环。

## 第一阶段：版本感知的多策略检索

检索默认在 **version 作用域**下运行：先重建 base commit 时刻的完整仓库视图（对每个路径取不晚于 base commit 的最新归档版本），再在视图内做 BM25、dense、结构扩展与融合。这样结果里不会出现同一路径的其他版本，也不会因为内容哈希去重而漏掉继承文件。开关见前端 “Version scope”、CLI `--scope`、API `scope` 字段；`commit` 保留旧的原始快照语义，用于复现历史实验。

- 审计：[reports/stage1_audit.md](reports/stage1_audit.md)
- 统一评测：[reports/stage1_evaluation.md](reports/stage1_evaluation.md)
- 进度与下一轮入口：[reports/stage1_progress.md](reports/stage1_progress.md)
- 第二阶段暂停快照：[reports/stage2_final.md](reports/stage2_final.md)、[reports/stage2_progress.md](reports/stage2_progress.md)

## 第二阶段：修复闭环（暂停于正式对照实验）

`scripts/repair/` 提供固定 RRF 上下文、隔离 Codex 修复、Docker 测试、失败归因、选择性补充检索与 A/B/C/D 统一运行器。正式 Version Scope 已验证 6 个 Stage 2 Commit 的全部 9,935 个可索引文件；正式四组实验尚未完成，详见第二阶段报告。

```bash
/home/three/ir-work/venvs/swerank/bin/python -m scripts.repair.run_experiment \
  --tasks scripts/repair/tasks_all.json --workers 3 \
  --codex-timeout 300 --test-timeout 900
```

运行前应核对 `results/eval/stage2_task_git_integrity.csv`，运行后使用 `scripts.repair.summarize` 汇总。Gold 与测试补丁只用于离线评测。

首次使用前需生成文档归档（一次性，约 3 秒；也可由 `IR_WORK` 指向其他数据根目录）：

```bash
/home/three/ir-work/venvs/swerank/bin/python scripts/build_doc_archive.py
```

统一评测（复用已有 dense 向量与图，不重新编码）：

```bash
/home/three/ir-work/venvs/swerank/bin/python scripts/eval/evaluate_app_methods.py \
  --qids results/adaptive/qids_version_22.json \
  --output results/eval/app_methods_22.jsonl \
  --summary results/eval/app_methods_22.summary.json
```

## 本轮新增：可运行的自适应代码检索原型

`app/` 现在提供一个真实的本地搜索应用：选择已索引仓库快照、粘贴 Bug 描述，查看严格文件排序、独立的结构扩展、检索策略、实际耗时和索引覆盖。后端支持 fixed BM25、fixed SweRank dense、fixed RRF、route-v2，以及 protected、confidence、selective 三种新融合，共七种策略。

启动（WSL Ubuntu，复用已有 CPU 环境与索引）：

```powershell
wsl.exe -- bash -lc 'cd /mnt/f/IR/IR && /home/three/ir-work/venvs/swerank/bin/python -m uvicorn app.server:app --host 127.0.0.1 --port 8010'
```

设计与接口见 `ADAPTIVE_RETRIEVAL.md` 和 `FUSION_DESIGN.md`；真实结果与消融见 `FUSION_EXPERIMENTS.md`；失败案例见 `FUSION_FAILURE_ANALYSIS.md`。

## 当前交付物

- `LITERATURE_REVIEW.md`：SWERank、LocAgent、SWE-Explore 与检索/修复基准的事实审计。
- `REPRODUCTION.md`：官方实现、版本、依赖、资源与复现边界。
- `BASELINE_RESULTS.md`：10 条真实 Bug Query 的 BM25 指标、逐 Query 排名与耗时。
- `FAILURE_ANALYSIS.md`：这 10 条 Query 的逐条失败归因，区分已确认、已否定与假设。
- `EVALUATION_AUDIT.md`：Recall@K / Hit@K / MRR@K / nDCG@K 的定义审计与多 Gold 处理。
- `PROTOCOL_CONTROLS.md`：版本感知检索对照（repo / base-commit 池）的设计、结果与局限。
- `RESEARCH_OPPORTUNITIES.md`：基于已审计局限提出的研究机会。
- `SWERANK_REPRODUCTION.md`：官方 SweRankEmbed-Small 在 CPU 上复现推理的资产审计、环境修复、协议与结果。
- `LOCAGENT_REPRODUCTION.md`：LocAgent 官方代码图构建与结构检索基线（无 LLM）的复现边界与结果。
- `METHOD_COMPARISON.md`：BM25 / SWERank / 结构检索 / 组合方法的同池对照。
- `RESEARCH_GAPS.md`：基于真实检索结果的痛点、失败案例与自适应检索证据。
- `REPRODUCTION_FEASIBILITY.md`、`BASELINE_PLAN.md`、`RESEARCH_GAPS.md`：首轮复现审计的补充版本。
- `configs/`、`results/`、`logs/`：样例配置、原始 smoke-test 结果和运行记录。

## 最小工具

`ir_tool/` 提供无第三方依赖的 JSONL 数据格式、BM25 风格稀疏检索和 Recall@K、MRR、NDCG@K 评价。它可以在 CPU 上用合成数据运行，用于先验证工程链路；真实数据和官方模型需要单独准备并通过配置显式传入。

```bash
python3 -m unittest discover -s tests -v
python3 -m ir_tool.cli --help
```

建议后续流程：先用 3--10 个脱敏/公开样例完成端到端 smoke test，再在获得批准后准备有限数据；任何模型下载、GPU 使用、外部 API 调用或 SWE-bench harness 运行都应单独记录并先确认资源预算。

## 数据隔离约定

检索器只接收 issue/query 与 base-commit 代码库。Gold patch、修改文件列表和测试标签只进入离线评价器；它们不得写入 query、索引文本、reranker 输入或运行时提示。所有逐 Query 原始排名和配置应保留，不以汇总表替代原始结果。
