# 复现可行性审计

## 资源审计（只读）

| 项目 | 观察值 | 影响 |
|---|---:|---|
| OS | WSL2, Linux 6.6.87 | 可运行 Python/CPU 工具；需要留意 WSL 与 Windows 挂载盘 I/O。 |
| CPU | 22 logical CPUs | 适合小规模并行索引，但不应直接使用官方 50 进程配置。 |
| Python | `/usr/bin/python3`, 3.12.3；无 `python` 命令 | 与 LocAgent/SWE-Explore 的 Python 3.12 要求接近；SWERank README 指定 3.11.9，建议隔离环境。 |
| RAM | 15 GiB total，约 13 GiB available；swap 4 GiB | 足够指标和小 corpus；不适合 7B/32B 未量化模型或多个 worker。 |
| GPU | 未发现 `nvidia-smi` | 无本地 GPU 证据；禁止假定可用显存。 |
| 磁盘 | `/mnt/f` 200G，总剩余约 108G | 可容纳轻量代码和少量缓存；完整多仓库快照/模型缓存需先估算。 |
| 现有任务 | 可见主要为 VS Code/Codex 服务，未见训练命令 | 不停止、不修改任何现有进程；后续运行前仍应再次检查。 |

## 依赖检查结论

本轮只检查解释器和系统资源，并已创建项目私有 `.venv`；没有安装任何第三方依赖，避免改变共享环境。当前没有证据表明 SWERank 的 pinned requirements 已安装，也没有证据表明模型、LocBench/SWE-Bench 处理数据或仓库快照已存在。安装完整 SWERank 依赖前仍要审查磁盘和 CPU-only 兼容性。

## 最小复现方案

1. 在项目目录创建隔离 Python 3.12 venv（或另行准备 Python 3.11.9），不改系统 Python。
2. 先仅运行本仓库无第三方依赖的 BM25/指标单元测试。
3. 准备 3--10 个公开 query 和对应 base-commit 代码文件，标签只存评价字段；不把 patch/标签传给检索器。
4. 如获批准，再下载一个官方 `SweRankEmbed-Small` 权重和最小处理数据子集，限制为 CPU、单进程、小 batch，保存版本与缓存清单。
5. 对每个 query 保存候选 doc/function id、rank、score、检索配置、seed、代码版本和资源记录，计算 Recall@K、MRR、NDCG@K；同时报告文件/函数粒度，禁止混算。
6. 只有 Retriever 结果稳定后，另行评估 reranker；不在本轮启动 GPU、vLLM、API 或完整 repair harness。

## 可行性判断

最适合复现的是 SWERank 的公开 Retriever 推理/评价接口和传统 IR 对照；最不适合当前机器的是 SweRankLLM、LocAgent 32B/Agent 流程和完整 SWE-bench 修复。LocAgent 可先做图 schema/索引代码阅读，必要时只运行一个小仓库的结构检索，不宣称复现论文结果。SWE-Explore 可作为独立的探索评价协议，但其 848 issue/203 repo 数据和快照不应在未经批准时下载。

另一个硬性阻塞是数据版本：论文的 300 条 SWE-Bench-Lite 与当前官方 534 条 Lite 不是同一测试集；在没有作者处理包或明确映射前，只能做小样本接口验证，不能给出“复现论文结果”的结论。
