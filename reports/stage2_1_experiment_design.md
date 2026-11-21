# Stage 2.1 实验设计与独立任务集冻结草案

日期：2026-11-20
状态：协议已冻结为 `2.1`；`django__django-13033` 已通过完整任务门禁并完成 A/B/C/D 真实运行，E 在硬截止前中断。其余 14 个候选仍未完成全部门禁。

## 1. 研究问题

研究问题是：真实修复失败后，哪些可观测证据足以区分“需要补充代码检索”和“应当继续修当前补丁”，并且补充检索相对单纯重试是否产生效果或效率收益。

Stage 2.1 不在旧 6 个 Bug 上宣称新规则有效。旧样本只用于开发、调试和轨迹回放；独立结论必须来自预先冻结的新任务和新的运行批次。

## 2. 输入与隔离约束

在线失败画像只能使用：

- Codex 捕获的实际 patch、Git status 和结构化事件；
- 已注入或已检索的候选文件；
- 真实 Docker 测试日志和 F2P/P2P 结果；
- 已记录的运行状态、超时和调用次数。

禁止使用：Gold Patch、Gold 文件列表、最终是否成功、上游提交或网络搜索来构造在线归因。Gold 信息仅用于离线检索指标和实验设计。

选择采用确定性规则而非轻量 LLM，原因是输入证据是结构化的、样本量很小，规则更容易审计和回放；低置信度保留为 UNKNOWN，避免模型再引入不可解释判断。

## 3. 失败类型与动作分离

### 3.1 类别

- `RETRIEVAL_GAP`：更符合缺少相关代码证据，例如空补丁、scratch-only 修改、测试 trace 指向未提供文件、或实质修改与已有证据不相交。
- `PATCH_ERROR`：已有相关证据但补丁为空操作、测试文件被修改、实现引起 P2P 回归，或 traceback 落到已修改产品源码。
- `ENVIRONMENT_ERROR`：Docker、依赖、CPU/内存等测试环境信号；不消耗检索预算。
- `UNKNOWN`：没有足够信号或低置信度，默认保留有界重修。

每条判断记录类别、置信度、支持证据和处理建议。类别输出不直接决定是否检索。

### 3.2 决策表

| 条件 | 动作 |
|---|---|
| 修复轮数达到上限 | STOP |
| 环境错误 | DIAGNOSE |
| 无实质源码补丁（空或 scratch-only）且仍有检索预算 | RETRIEVE |
| RETRIEVAL_GAP 且置信度 >= 0.50 | RETRIEVE |
| 只改测试文件 | REVISE |
| PATCH_ERROR | REVISE |
| 低置信 RETRIEVAL_GAP / UNKNOWN | 有界 REVISE；若工作树仍无实质源码，允许一次 RETRIEVE |

检索预算耗完以后，高置信检索缺口也只能 REVISE 或 STOP，不能无限循环。

## 4. A/B/C/D/E 对照

新独立任务应统一运行五组：

| 组 | 初次 RRF | 首轮失败反馈 | 二检索 | 追加修复 |
|---|---|---|---|---|
| A | 否，Codex 自主搜索 | 是 | 否 | 第二轮 |
| B | 是 | 否，盲重试 | 否 | 第二轮 |
| C | 是 | 是 | 固定一次 | 第二轮 |
| D | 是 | 是 | 由失败画像和预算决定 | 第二轮 |
| E | 是 | 是 | 否 | 第二轮 |

原 Stage 2 的 `B-rrf-once` 在第二轮也接收失败反馈，因此它与 E 的逻辑重复。该历史定义不修改；Stage 2.1 另设 `B-rrf-blind-retry`：保留初次 RRF 和上一轮补丁，但第二轮不接收测试失败报告。E 则接收与 C/D 相同的真实失败反馈后直接重修、不追加外部检索。B 与 E 的差异因此只是“是否看到失败反馈”，而两者都控制了一次再次尝试。

运行器实现：

- Stage 2.1 默认 arm 为 A、`B-rrf-blind-retry`、C、D、E；历史 `B-rrf-once` 仅作为显式 legacy arm 保留；
- E 通过 `--arms E-feedback-retry` 与新批次一起显式启用；
- E 与 B 都只注入初次 RRF并执行第二轮，但 B 不看反馈，E 看反馈；
- E 复用相同 Codex/测试超时、总预算、最大轮数和失败反馈生成器。

本轮启动了 E 的真实首轮，但硬截止时没有结果，因此不计为完成 arm，也不对 E 的效果作结论。

## 5. 新独立任务集候选

生成器：`scripts/repair/select_independent_candidates.py`
固定结果：`results/repair/stage2_1_candidates.json`
随机种子：`20261120`。实际排序为 `SHA256(seed:qid)`，不是 Python 随机状态。

选择规则：

1. 仅使用现有 evaluator 支持的三类仓库；
2. 排除原 6 个开发/诊断 Bug；
3. base commit 必须存在于本地 Git mirror；
4. F2P 非空且不超过 20 项；
5. P2P 非空且不超过 100 项；
6. Gold Patch 只用于限制离线规模，修改 1–4 个文件；
7. 每个仓库固定 5 条，版本按哈希顺序轮转后按哈希补足；
8. 选择时不读取任何 A/B/C/D/E 结果、Codex 轨迹或检索输出。

| Bug | 仓库 | 版本 | Base commit | Git commit 已核验 |
|---|---|---|---|---|
| `django__django-13033` | django/django | 3.2 | `a59de6e89e8dc1f3e71c9a5a5bbceb373ea5247e` | 是 |
| `django__django-14053` | django/django | 4.0 | `179ee13eb37348cd87169a198aec18fedccc8668` | 是 |
| `django__django-10880` | django/django | 3.0 | `838e432e3e5519c5383d12018e6c78f8ec7833c1` | 是 |
| `django__django-16408` | django/django | 5.0 | `ef85b6bf0bc5a8b194f0724cf5bbedbcee402b96` | 是 |
| `django__django-12851` | django/django | 3.1 | `ccb1cfb64e919e163c51995ed99bff3c92d7d006` | 是 |
| `sphinx-doc__sphinx-9698` | sphinx-doc/sphinx | 4.3 | `f050a7775dfc9000f55d023d36d925a8d02ccfa8` | 是 |
| `sphinx-doc__sphinx-9128` | sphinx-doc/sphinx | 4.0 | `dfdc7626b5dd06bff3d326e6efddc492ef00c471` | 是 |
| `sphinx-doc__sphinx-8264` | sphinx-doc/sphinx | 3.3 | `d1f8dddeff742ca09dca6ab829410248b919a5c5` | 是 |
| `sphinx-doc__sphinx-10323` | sphinx-doc/sphinx | 5.0 | `31eba1a76dd485dc633cae48227b46879eda5df4` | 是 |
| `sphinx-doc__sphinx-7501` | sphinx-doc/sphinx | 3.0 | `50d2d289e150cb429de15770bdd48a723de8c45d` | 是 |
| `sympy__sympy-23534` | sympy/sympy | 1.11 | `832c24fec1046eaa544a4cab4c69e3af3e651759` | 是 |
| `sympy__sympy-20049` | sympy/sympy | 1.7 | `d57aaf064041fe52c0fa357639b069100f8b28e1` | 是 |
| `sympy__sympy-24152` | sympy/sympy | 1.12 | `b9af885473ad7e34b5b0826cb424dd26d8934670` | 是 |
| `sympy__sympy-15017` | sympy/sympy | 1.2 | `6810dee426943c1a2fe85b5002dd0d4cf2246a05` | 是 |
| `sympy__sympy-22080` | sympy/sympy | 1.10 | `3f8c8c2377cb8e0daaf8073e8d03ac7d87580813` | 是 |

可复现筛选池：Django 94 条、Sphinx 102 条、SymPy 268 条。

当前验证状态：

- 15/15 base commit 与 commit tree 已在本地 mirror 中核验；
- 1/15 已从真实 Git 物化并验证物化 tree 与权威 base tree 一致；
- 1/15 已导出 Version Scope 快照并执行检索核验；
- 1/15 已生成对应结构图；
- 1/15 已通过 Docker base 负对照和 Gold 正对照；
- 1/15 已进入正式实验。

因此只有 `django__django-13033` 是可运行任务；其余候选不能直接运行 Codex，也不能混入正式对照。

正式批次冻结 provenance：代码提交 `5766ed1444c7c2bb60e36253ece0945b4ea7edda`，代码 diff SHA256 `2239fc18b9b42b31b0b6c07b00fa6284aa379f38d118caeb18641e5be86571e6`，配置 SHA256 `cc9ca8b4f0ac2c38b084aab3ebc3924aacc3df90091eeaf9160cc6895b5a21a3`。

## 6. 正式运行前的冻结门禁

每个候选必须依次满足：

1. 从真实 mirror 物化 base commit，工作树 tree SHA 与 commit tree SHA 相同；
2. 在干净 base 上真实运行测试：F2P 应失败，P2P 应通过；
3. 应用隐藏测试补丁后，Gold Patch 能令 F2P 通过且不引入 P2P 回归；
4. 导出同一个 base commit 的 Version Scope 快照；
5. 生成相应的结构图，确认无未来 commit 内容泄漏；
6. 初次检索记录 `scope=version`、`source=git`、`verified=true`；
7. 冻结任务清单、代码 diff SHA256、配置 SHA256、模型、推理强度、超时和预算；
8. 冻结后才运行 A/B/C/D/E，失败 arm 也必须保存，不能按结果筛选重跑。

若需要新的 dense 表示，应检查现有缓存增量能力和已编码 corpus，不重新编码整个数据集。当前 6 个 snapshot 无法直接覆盖 15 个新 base commit，这是下一轮的第一项工程路径。

## 7. 指标与解释边界

必须记录：

- 检索：Recall@10、MRR@10、首次 Gold 覆盖、二次新增相关文件、检索耗时；
- 修复：首轮/最终成功、F2P、P2P、回归、Codex 正常结束/超时/超时前已有补丁；
- 效率：墙钟、Codex 调用、输入/缓存输入/缓存写入/输出 Token、检索和测试耗时。

Token 只有在所有相关 `turn.completed` 事件可归属时记为精确值；只有部分 turn 完成时记为 lower bound；没有可靠 usage 时记为 NA。禁止以 0 代替缺失，也禁止用耗时估算精确 Token。

6–15 个 Bug 仍然是小样本。逐 Bug 配对结果应展示原始方向和不确定区间；不因 1 个 Bug 的差异宣称统计显著，也不把 Recall@10 当作修复成功率。

## 8. 四小时轮次的冻结与解释澄清

本轮没有改变 FailureProfile 的分类规则、阈值或检索参数。实验使用的模型仍为 `gpt-6-sol`、reasoning `medium`，Codex 单次上限 600 秒、测试上限 900 秒、arm 上限 2,400 秒、最多 2 轮；B/C/D/E 均使用 `scope=version`、RRF Top-10。

各 arm 的协议边界保持为：

- A-native：不注入外部 IR；允许 Codex 自行搜索；失败后重试。
- B-rrf-blind-retry：注入初次 RRF；失败后不提供测试反馈，不补充检索。
- C-fixed-second：注入初次 RRF；首轮失败后固定追加一次检索，并合并初始与补充证据。
- D-selective：注入初次 RRF；首轮失败后由冻结的 FailureProfile 决定重写补丁或追加检索。
- E-feedback-retry：注入与 B/C/D 相同的初次 RRF；失败后提供反馈，但不追加外部检索。

批次 provenance 以每个 `run.json` 为准。`final_stage2_1_r1` 与 `final_stage2_1_r1_e1` 的代码 diff SHA256 相同；`final_stage2_1_r2` 和 `final_stage2_1_r3` 使用同一代码提交，但任务清单扩充后配置 SHA 不同。因此可以比较同一 Bug 内的 arm，不能把跨 Bug 的 wall time 或 Token 差异当成纯粹的 arm 效果。

本轮新增的证据边界是：`django__django-12851` 出现真实补丁错误，但 A/B/C 均未修复；C 的补充检索新增了文件，未新增 Gold 文件，最终补丁与 A/B 相同。该案例可用于诊断，不足以验证 D 的决策收益。
