# Matplotlib 25775 完整案例分析：D+ 第二轮成功

## 1. 证据身份与最终结果

| 项目 | 真实值 |
|---|---|
| QID | **matplotlib__matplotlib-25775** |
| 仓库 | matplotlib/matplotlib |
| Base commit | **26224d96066b5c60882296c551f54ca7732c0af0** |
| SWE-bench version 字段 | 3.7 |
| 构建日志版本 | 3.8.0.dev1194+g26224d960 |
| 方法 | S23-D+ / d-plus-v1 |
| 轮次 | 2 |
| 第二轮官方 F2P | 7/7 |
| 第二轮 P2P | 89 项运行，0 回归 |
| 官方 resolved | true |
| 官方测试日志 | 99 passed, 10 skipped in 12.60s |

该案例的重点是一次真实失败如何改变下一次执行。第一轮并没有产生可评分的源码 Patch；第二轮收到第一轮的源码文件反馈后，仍在同一份初始检索证据上修订，没有触发补充检索，在硬超时前保存了源码修改。第二轮最终通过官方测试。

日志只能证明“反馈约束 + 同一检索证据 + 新补丁 + 官方测试通过”这一链路，不能证明某个 Top-10 候选或某一条调用关系单独导致了成功。

## 2. 原始 Bug 描述

原始描述保留如下：

> [ENH]: Add get/set_antialiased to Text objects
> ### Problem
>
> Currently, Text objects always retrieve their antialiasing state via the global rcParams["text.antialias"], unlike other artists for which this can be configured on a per-artist basis via set_antialiased (and read via set_antialiased).
>
> ### Proposed solution
>
> Add similar getters/setters on Text objects (also adjusting Annotations accordingly, if needed) and use that info in the drawing stage.
>
> Should be relatively easy to implement, except that the slight fiddling needed with backends requires some understanding of backend code (I think we need to replace the access to rcParams["text.antialiased"] by going through the GraphicsContext state).

问题背景是 Text 的每个实例只能读取全局 rcParams，没有独立状态。其他 Artist 已有 set_antialiased 等实例属性。目标需要同时覆盖 Text 状态、Annotation 继承、绘制路径和后端渲染。

## 3. Base 失败测试与异常

Base 测试结果为：

~~~text
9 failed, 92 passed, 8 skipped
~~~

官方 test spec 中的 7 项 F2P 是：

~~~text
lib/matplotlib/tests/test_text.py::test_set_antialiased
lib/matplotlib/tests/test_text.py::test_get_antialiased
lib/matplotlib/tests/test_text.py::test_annotation_antialiased
lib/matplotlib/tests/test_text.py::test_text_antialiased_off_default_vs_manual[png]
lib/matplotlib/tests/test_text.py::test_text_antialiased_off_default_vs_manual[pdf]
lib/matplotlib/tests/test_text.py::test_text_antialiased_on_default_vs_manual[png]
lib/matplotlib/tests/test_text.py::test_text_antialiased_on_default_vs_manual[pdf]
~~~

Base 中失败 9 项，比官方 F2P 多出两个 SVG 参数化用例。它们在 spec 外，失败原因是当前环境没有 Inkscape，而官方评分不把这两个 SVG 用例作为 F2P。

Base 代表性断言与异常：

~~~python
txt = Text(.5, .5, "foo\nbar")
assert txt._antialiased == mpl.rcParams['text.antialiased']
~~~

~~~text
AttributeError: 'Text' object has no attribute '_antialiased'
~~~

~~~python
txt2 = Text(.5, .5, "foo\nbar", antialiased=True)
~~~

~~~text
AttributeError: 'Text' object has no property 'antialiased'
~~~

~~~python
annot = Annotation("foo\nbar", (.5, .5), antialiased=True)
~~~

~~~text
AttributeError: 'Annotation' object has no property 'antialiased'
~~~

预期行为：

- Text 构造后从 text.antialiased 初始化私有状态；
- get/set_antialiased 可读写该状态；
- Annotation 通过 Text 的构造与属性机制继承；
- Text.draw 将实例状态写入 GraphicsContext；
- Agg 与 Cairo 后端从 GraphicsContext 读取，而不是直接读 rcParams。

## 4. Query 分析与特征提取

| 特征 | 值 | 对检索的影响 |
|---|---:|---|
| 字符数 | 716 | 包含背景、方案和实现提示 |
| 词数 | 98 | 文本较长 |
| 反引号 span | 3 | 含多个代码词 |
| 代码标识符 | 2 | set_antialiased、GraphicsContext |
| 明确文件路径 | 0 | 仍无路径 |
| traceback | 否 | 无异常栈 |
| 异常关键词 | 0 | 文本中没有抛出异常名 |
| 精确锚点 | 2 | 两个 API/类型名 |
| 锚点密度 | 2.041 | 有可用的精确语义锚点 |
| 路由 | R3 | hedged-fusion |
| BM25 / Dense 路由权重 | 0.5 / 0.5 | 平衡融合 |

路由原因：

~~~text
mixed or weak evidence, keeping balanced fusion
(code_symbols=2, error_keywords=0, words=98)
~~~

分析结果不是把两个锚点直接映射为唯一文件。set_antialiased 在 Text、GraphicsContext、Patch 等类中均可出现，GraphicsContext 又由多个后端继承，所以仍保留 BM25、Dense 和结构信号共同排序。

## 5. BM25、Dense、结构信号的真实计算

### 5.1 BM25

Matplotlib 检索在 9789 个函数记录中进行。BM25 先过滤测试记录，再以路径、限定名、签名、docstring 和源码构建函数文档。参数仍为：

\[
k_1=1.2,\qquad b=0.75
\]

BM25 原始分与 Dense 原始分不直接相加，只分别转成名次进入 RRF。

### 5.2 Dense 的真实模式

历史记录明确：

~~~json
{
  "mode": "file_proxy",
  "reason": "bounded function embeddings did not improve dev localization"
}
~~~

函数 Dense 分来自其所在文件向量，并减去函数跨度惩罚：

\[
S_{\mathrm{Dense,func}}(f)
=\cos(q,v_{\mathrm{file}(f)})
-0.0001(\mathrm{end\_line}-\mathrm{start\_line})
\]

因此 Top-10 中的 Dense 名次会出现 3004、2948、3990 等较大的数。RendererCairo.draw_text 的 Dense 原始分为 0.181443，名次 3004。Text._preprocess_math 的 Dense 原始分 0.463272，是 Top-10 中最高值，名次 84；其高 Dense 分主要由 text.py 文件级语义带来。

### 5.3 结构信号

| 信号 | 实际方法 | 代表现象 |
|---|---|---|
| Symbol | 函数名、限定名、调用名与 Query 符号重合 | GraphicsContextCairo.set_antialiased 的 Symbol 名次 3 |
| Path | 路径、分段和 basename 的平衡词项重合 | 历史函数记录写为 null，审计恢复具体函数级名次 |
| Graph | 从 BM25/Symbol 种子扩展 1 跳调用与同文件关系 | RendererCairo.draw_text 的 Graph 名次 4 |
| Test | 公开测试与 API 使用映射到实现 | 本案例 Top-10 均未进入 Test 列表 |

## 6. 权重、归一化与融合

权重仍为：

| 信号 | 权重 |
|---|---:|
| BM25 | 0.30 |
| Dense | 0.25 |
| Symbol | 0.20 |
| Path | 0.10 |
| Graph | 0.10 |
| Test | 0.02 |
| RRF k | 60 |

\[
S_0(c)=\sum_s\frac{w_s}{60+r_s(c)}
\]

\[
S(c)=S_0(c)\left(1+0.05\frac{a(c)}{6}\right)
\]

Matplotlib 历史记录明确 coarse_file_ranking=false，因此函数融合没有应用 OrderFlow 的 coarse file prior。文件级重建只用于解释候选来源，不能反写成函数最终排序依据。

## 7. 历史函数 Top-10 与原始得分

历史函数排名与融合分来自 [matplotlib_retrieval_d_plus.json](artifacts/matplotlib_retrieval_d_plus.json)。历史 JSON 的函数级 Path 名次为空，冻结审计 [matplotlib_rrf_audit.json](artifacts/matplotlib_rrf_audit.json) 与精确复算 [matplotlib_exact_rrf.json](artifacts/matplotlib_exact_rrf.json) 分别恢复了函数 ID 的 Path 名次。机器可读表 [matplotlib_functions_fusion_top10_historical.csv](artifacts/matplotlib_functions_fusion_top10_historical.csv) 将历史排名、历史融合分、精确复算与审计复算分栏保存。

| 排名 | 函数 | BM25 原始(名次) | Dense 原始(名次) | Symbol 名次 | Path 名次* | Graph 名次 | 历史融合分 |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | RendererCairo.draw_text | 37.768889 (4) | 0.181443 (3004) | 5 | 514 / 534† | 4 | 0.00989787 |
| 2 | GraphicsContextCairo.set_antialiased | 40.449889 (1) | 0.183643 (2948) | 3 | 523 / 543† | 1068 | 0.00871297 |
| 3 | TextPath.__init__ | 34.828408 (7) | 0.305874 (513) | 88 | — | 10 | 0.00795030 |
| 4 | Legend.__init__ | 25.816276 (33) | 0.157094 (3990) | 14 | — | 8 | 0.00770952 |
| 5 | GraphicsContextBase.set_antialiased | 37.937052 (3) | 0.176284 (3226) | 42 | 165 / 159† | 1091 | 0.00759357 |
| 6 | Text._preprocess_math | 30.598448 (14) | 0.463272 (84) | 269 | 1183 / 1218† | 2488 | 0.00673319 |
| 7 | _get_backend_mod | 39.179751 (2) | 0.137116 (5153) | 142 | — | 99 | 0.00672255 |
| 8 | RendererCairo.get_text_width_height_descent | 18.779214 (152) | 0.181643 (3001) | 4 | 517 / 537† | 3 | 0.00659088 |
| 9 | switch_backend | 33.182061 (9) | 0.123816 (5554) | 651 | — | 2 | 0.00649611 |
| 10 | RendererPDFPSBase.get_text_width_height_descent | 18.458619 (169) | 0.279306 (573) | 12 | 385 / 405† | 7 | 0.00639961 |

* 表示历史记录没有写函数级 Path 名次，审计恢复后才有数值。

† “精确复算名次 / 审计恢复名次”并列展示。两份审计使用相同冻结源码与索引资产，但 Path 列表构造存在少量位置差；报告不把二者混成同一个历史值。

## 8. 代表候选的逐步计算

### 8.1 RendererCairo.draw_text

使用精确复算恢复的 Path 名次 514：

\[
\begin{aligned}
\mathrm{BM25}&=\frac{0.30}{60+4}=0.0046875000\\
\mathrm{Dense}&=\frac{0.25}{60+3004}=0.0000815927\\
\mathrm{Symbol}&=\frac{0.20}{60+5}=0.0030769231\\
\mathrm{Path}&=\frac{0.10}{60+514}=0.0001742160\\
\mathrm{Graph}&=\frac{0.10}{60+4}=0.0015625000
\end{aligned}
\]

Test 未命中，因此：

\[
S_0=0.0095845721
\]

五路命中，\(a=5\)：

\[
S=0.0095845721\times(1+0.05\times5/6)
=0.0099839293
\]

审计恢复 Path 名次 534 时：

\[
\mathrm{Path}=\frac{0.10}{60+534}=0.0001683502
\]

\[
S_0=0.0095768659
\]

\[
S=0.0095768659\times1.0416666667
=0.0099759020
\]

历史持久化分为 0.00989787。三个值分别是历史值、精确复算值和审计恢复值，不能互相替代。

这个候选的 BM25、Symbol、Graph 与审计 Path 都命中，说明其相关性不只依赖 Dense。Dense 在该模式下反而是弱项。

### 8.2 GraphicsContextBase.set_antialiased

精确复算 Path 名次 165：

\[
\begin{aligned}
\mathrm{BM25}&=\frac{0.30}{63}=0.0047619048\\
\mathrm{Dense}&=\frac{0.25}{60+3226}=0.0000760803\\
\mathrm{Symbol}&=\frac{0.20}{60+42}=0.0019607843\\
\mathrm{Path}&=\frac{0.10}{60+165}=0.0004444444\\
\mathrm{Graph}&=\frac{0.10}{60+1091}=0.0000868809
\end{aligned}
\]

\[
S_0=0.0073361008
\]

五路命中：

\[
S=0.0073361008\times1.0416666667
=0.0076417717
\]

审计表因 Path 名次为 159，给出 S0=0.0073422714、最终值 0.0076481994。历史值为 0.00759357。名次结论一致，分数存在轻微恢复边界差异。

## 9. 函数调用关系与跨文件证据

~~~mermaid
flowchart TD
  T[Text.set_antialiased] --> TS[Text._antialiased]
  T --> D[Text.draw]
  D --> GC[GraphicsContextBase.set_antialiased/get_antialiased]
  GC --> RA[RendererAgg.draw_text]
  GC --> RC[RendererCairo.draw_text]
  RC --> FO[cairo.FontOptions.set_antialias]
  RA --> FG[font.draw_glyphs_to_bitmap]
~~~

跨文件证据的实际意义：

- text.py 提供 Text 状态和绘制时状态传递；
- backend_bases.py 提供 GraphicsContext 的通用状态；
- backend_agg.py 的绘制函数读取 GraphicsContext；
- backend_cairo.py 同时包含绘制读取点和 Cairo GraphicsContext 的 setter。

最终成功的三文件源码状态覆盖了 Text 状态、Agg 和 Cairo 路径。

## 10. 实际 Evidence Pack 与信息预算

原始检索命令：

~~~text
scripts.s23.stage2_3_retrieval
--case-id matplotlib__matplotlib-25775
--method function
--budget 5000
--attempt 1
~~~

原始检索进程耗时 9.84 s，检索器内部耗时 8.331 s。

| 指标 | 实际值 |
|---|---:|
| 候选函数 | 29 |
| 保留 | 12 |
| 预算排除 | 17 |
| 保留估算 Token | 4943 |
| 排除项估算 Token | 4890 |
| 候选总量代理 | 9833 |
| repeated_evidence | 0 |
| 函数覆盖后文件块 | 0 |
| 预算 | 5000 |

信息量变化：

- 29 个候选的预算代理总量为 4943 + 4890 = 9833；
- 保留 12 个候选后，实际交付 4943；
- 估算保留比例是 4943 / 9833 = 50.27%；
- 这里的 Token 是确定性预算代理，不是 API 计费 Token；
- 17 个排除项主要是预算不足，不是相关性评分低于零。

去重与预算要分开解释：`repeated_evidence=0` 表示没有重复交付同一 Evidence Key；`file_blocks_after_function_coverage=0` 表示函数正文覆盖后不再注入文件正文块。29 个候选中有 12 个函数正文实际进入交付，17 个因 5000 Token 代理预算被排除。`d_plus_context` 同时记录 Prompt 组装前后的 16179 与 16549 字符，这两个数也不是 API Token。

保留的 12 个条目：

| 顺序 | 函数 | 估算 Token |
|---:|---|---:|
| 1 | RendererCairo.draw_text | 483 |
| 2 | TextPath.__init__ | 442 |
| 3 | Legend.__init__ | 432 |
| 4 | RendererPDFPSBase.get_text_width_height_descent | 507 |
| 5 | RendererAgg.get_text_width_height_descent | 496 |
| 6 | Animation.save | 445 |
| 7 | Patch.update_from | 428 |
| 8 | Text._preprocess_math | 423 |
| 9 | GraphicsContextBase.set_antialiased | 303 |
| 10 | _get_backend_mod | 340 |
| 11 | RcParams._get | 389 |
| 12 | Text.set_clip_on | 255 |

关键边界：

- GraphicsContextCairo.set_antialiased 虽在融合 Top-2，却在 Evidence Ledger 中因预算被排除；
- Text.__init__ 不是 Top-10 的直接函数候选；
- Text._preprocess_math 与 Text.set_clip_on 被保留；
- RendererAgg.get_text_width_height_descent 被保留，但最终修改的是同文件的 draw_text；
- 不能把未被保留的候选说成“没有影响”，也不能声称某候选必然直接触发了修改。

完整账本：[evidence_pack_matplotlib.csv](artifacts/evidence_pack_matplotlib.csv)、[matplotlib_retrieval_d_plus.json](artifacts/matplotlib_retrieval_d_plus.json)。

## 11. 文件排序的两个口径

历史 JSON 的 ranked_files 实际重复记录函数结果，同一文件可出现多次。例如 backend_cairo.py 在排名 1、2、8 都有记录。不能把这个列表误写成 10 个唯一文件。

从 ranked_paths 去重得到的函数展示路径顺序：

| 排名 | 文件 |
|---:|---|
| 1 | lib/matplotlib/backends/backend_cairo.py |
| 2 | lib/matplotlib/textpath.py |
| 3 | lib/matplotlib/legend.py |
| 4 | lib/matplotlib/backend_bases.py |
| 5 | lib/matplotlib/text.py |
| 6 | lib/matplotlib/pyplot.py |
| 7 | lib/matplotlib/backends/_backend_pdf_ps.py |
| 8 | lib/matplotlib/__init__.py |
| 9 | lib/matplotlib/backends/backend_agg.py |
| 10 | lib/matplotlib/patches.py |

冻结源码重建的 coarse file fusion 是另一个独立口径：

| 排名 | 文件 | 重建融合分 |
|---:|---|---:|
| 1 | lib/matplotlib/backend_bases.py | 0.08304226 |
| 2 | lib/matplotlib/backends/backend_pdf.py | 0.05643966 |
| 3 | lib/matplotlib/axes/_base.py | 0.05015205 |
| 4 | lib/matplotlib/artist.py | 0.04303374 |
| 5 | lib/matplotlib/figure.py | 0.03939575 |
| 6 | lib/matplotlib/collections.py | 0.03404326 |
| 7 | lib/matplotlib/__init__.py | 0.03330461 |
| 8 | lib/matplotlib/backends/backend_cairo.py | 0.02861115 |
| 9 | lib/matplotlib/patches.py | 0.02787637 |
| 10 | lib/matplotlib/widgets.py | 0.02761724 |

其中 text.py 重建名次 12，backend_agg.py 名次 28。该表来自冻结源码的纯计算重建，用于展示 coarse 文件阶段；历史记录明确 coarse_file_ranking=false，所以它不是实际函数融合依据。

机器可读文件：[matplotlib_unique_ranked_paths.csv](artifacts/matplotlib_unique_ranked_paths.csv)、[matplotlib_reconstructed_file_fusion.csv](artifacts/matplotlib_reconstructed_file_fusion.csv)。

## 12. 第一轮真实过程

第一轮 Prompt 为 16840 字符，输入是同一份初始检索证据。

实际结果：

| 指标 | 第一轮 |
|---|---:|
| Codex 耗时 | 601.42 s |
| 状态 | timeout_without_patch |
| 软超时 | true |
| 硬终止 | true |
| Patch | 0 B |
| 修改文件 | 8 个 SVG |
| 官方结果 | empty-patch |
| 官方 F2P | 0/0 |
| P2P | 0 运行 |
| usage 状态 | missing_turn_completed |

8 个文件是：

~~~text
lib/matplotlib/mpl-data/images/back-symbolic.svg
lib/matplotlib/mpl-data/images/filesave-symbolic.svg
lib/matplotlib/mpl-data/images/forward-symbolic.svg
lib/matplotlib/mpl-data/images/help-symbolic.svg
lib/matplotlib/mpl-data/images/home-symbolic.svg
lib/matplotlib/mpl-data/images/move-symbolic.svg
lib/matplotlib/mpl-data/images/subplots-symbolic.svg
lib/matplotlib/mpl-data/images/zoom_to_rect-symbolic.svg
~~~

这些是工作树变更，不是源码补丁。由于没有源码 Patch，官方评分记录为 empty-patch。

第一轮归因：

~~~json
{
  "category": "RETRIEVAL_GAP",
  "confidence": 0.62
}
~~~

证据是“源码 Patch 与检索证据没有重叠”，同时列出 SVG 变更和已检索文件。该归因是系统记录，不能理解成检索结果本身完全无效。

## 13. 第一轮到第二轮的真实决策

决策文件：

~~~json
{
  "attempt": 1,
  "action": "REVISE_PATCH",
  "should_retrieve": false,
  "reason": "patch-only retry; current evidence is retained"
}
~~~

虽然归因建议“consider one bounded supplemental retrieval”，实际决策明确是补丁修订，不补充检索。

第二轮修复命令仍传入：

~~~text
--retrieval .../initial/retrieval_d_plus.json
~~~

第二轮 attempt 记录：

| 字段 | 值 |
|---|---|
| feedback_applied | true |
| 补充检索 | 否 |
| 复用检索文件 | initial/retrieval_d_plus.json |
| 检索阶段次数 | 1，仅初始检索 |
| Prompt | 17395 字符 |
| Codex 耗时 | 601.05 s |
| 状态 | timeout_with_patch |
| patch_before_timeout | true |
| 数值置信度 | missing（第二轮记录没有 confidence 字段） |

因此真实第二轮不是“补充检索后成功”，而是“保留初始证据、加入上一轮源码反馈、只修订源码 Patch”。

## 14. 两轮 Prompt 的真实差异

第一轮 Prompt：16840 字符。

第二轮 Prompt：17395 字符。

增量为：

~~~text
17395 - 16840 = 555 chars
~~~

第二轮实际新增内容：

~~~text
## Result of your previous attempt (real test run)
Previous patch files: lib/matplotlib/mpl-data/images/back-symbolic.svg, ...
Revise only the source patch and retain the supplied evidence.
~~~

同时保留原检索证据和 D+ 执行预算。新增内容改变了第二轮的操作目标：第一轮留下的 8 个 SVG 文件被明确列为上一轮 Patch，要求只修订源码。

附件：

- [matplotlib_attempt1_prompt.md](artifacts/matplotlib_attempt1_prompt.md)
- [matplotlib_attempt2_prompt.md](artifacts/matplotlib_attempt2_prompt.md)
- [matplotlib_attempt1_feedback.txt](artifacts/matplotlib_attempt1_feedback.txt)

## 15. 第二轮实际修改与三文件边界

第二轮工作树实际修改三个源码文件：

~~~text
lib/matplotlib/text.py
lib/matplotlib/backends/backend_agg.py
lib/matplotlib/backends/backend_cairo.py
~~~

第二轮持久化 patch.diff 只含：

~~~text
lib/matplotlib/backends/backend_agg.py
lib/matplotlib/backends/backend_cairo.py
~~~

持久化 Patch 为 1759 B、35 行。官方评测命令同时传入：

~~~text
--patch .../attempt-2/patch.diff
--tree /mnt/f/IR/.ir_agent_workspaces/.../repo
~~~

评测器同步整棵 workspace，官方日志 git diff 显示三个源码文件。因此：

- 落盘 Patch：两个文件；
- workspace 源码状态：三个文件；
- 官方实际评测输入：两文件 Patch + 三文件 workspace；
- 成功结论只对这次官方评测组合成立。

这不是把两文件 Patch 单独认证为成功，也不能忽略 text.py 的实际作用。

## 16. 修改前后代码

### 16.1 text.py

修改前没有 Text 级状态，draw 时也不把实例值写入 GC。

修改后：

~~~python
self.set_antialiased(mpl.rcParams['text.antialiased'])
~~~

~~~python
self._antialiased = other._antialiased
~~~

~~~python
gc.set_antialiased(self.get_antialiased())
~~~

~~~python
def get_antialiased(self):
    """Return whether antialiased rendering is used."""
    return self._antialiased

def set_antialiased(self, antialiased):
    """
    Set whether to use antialiased rendering.

    Parameters
    ----------
    antialiased : bool
    """
    self._antialiased = antialiased
    self.stale = True
~~~

### 16.2 backend_agg.py

修改前：

~~~python
font.draw_glyphs_to_bitmap(
    antialiased=mpl.rcParams['text.antialiased'])
~~~

修改后：

~~~python
font.draw_glyphs_to_bitmap(antialiased=gc.get_antialiased())
~~~

### 16.3 backend_cairo.py

修改前：

~~~python
opts.set_antialias(
    cairo.ANTIALIAS_DEFAULT if mpl.rcParams["text.antialiased"]
    else cairo.ANTIALIAS_NONE)
~~~

~~~python
def set_antialiased(self, b):
    self.ctx.set_antialias(
        cairo.ANTIALIAS_DEFAULT if b else cairo.ANTIALIAS_NONE)
~~~

修改后：

~~~python
opts.set_antialias(
    cairo.ANTIALIAS_DEFAULT if gc.get_antialiased()
    else cairo.ANTIALIAS_NONE)
~~~

~~~python
def set_antialiased(self, b):
    super().set_antialiased(b)
    self.ctx.set_antialias(
        cairo.ANTIALIAS_DEFAULT if b else cairo.ANTIALIAS_NONE)
~~~

Cairo setter 调用 super 后，GraphicsContext 的状态与 Cairo context 同步，draw_text 才能通过 get_antialiased 读到实例设置。

完整 diff：

- [matplotlib_workspace_source.diff](artifacts/matplotlib_workspace_source.diff)
- [matplotlib_workspace_text.diff](artifacts/matplotlib_workspace_text.diff)
- [matplotlib_attempt2_persisted.patch.diff](artifacts/matplotlib_attempt2_persisted.patch.diff)

## 17. 第二轮执行反馈与真实证据链

第二轮在超时前执行并保存过以下检查：

- git diff --check 对三个源码文件返回 0；
- compileall 对三个文件返回 0；
- py_compile 对三个文件返回 py_compile passed；
- 后续一次 bash 版 git diff --check 因 Windows error 1920 启动失败；
- 这属于基础设施失败，不应写成源码检查失败。

官方评测随后完成：

~~~text
FAIL_TO_PASS: 7/7
PASS_TO_PASS: 89 ran
PASS_TO_PASS regressions: 0
resolved: true
~~~

官方日志尾部：

~~~text
PASSED lib/matplotlib/tests/test_text.py::test_set_antialiased
PASSED lib/matplotlib/tests/test_text.py::test_get_antialiased
PASSED lib/matplotlib/tests/test_text.py::test_annotation_antialiased
======================= 99 passed, 10 skipped in 12.60s ========================
~~~

## 18. Token、缓存、时间与费用

两轮 Codex 调用都没有 turn.completed，因此 API Usage 全部记为 missing：

| 指标 | 第一轮 | 第二轮 |
|---|---:|---:|
| 输入 Token | missing | missing |
| 缓存输入 Token | missing | missing |
| 输出 Token | missing | missing |
| 总 Token | missing | missing |
| 费用 | missing | missing |
| usage_status | missing_turn_completed | missing_turn_completed |

不能把缺失值填成 0，也不能用 Evidence 估算 Token 代替 API Token。

时间：

| 阶段 | 第一轮 | 第二轮 | 合计 |
|---|---:|---:|---:|
| 检索 | 9.84 s，共用初始检索 | 0 s，复用 | 9.84 s |
| Codex | 601.42 s | 601.05 s | 1202.47 s |
| 测试过程 | 0 s | 182.35 s | 182.35 s |
| 阶段加和 | 611.26 s | 783.40 s | 1394.66 s |

`run.json` 记录的总耗时为 1473.38 s。它与三个阶段加和相差 78.72 s，属于汇总记录中未分类的调度与评测开销；历史记录不足以把这 78.72 s 精确拆到子阶段，因此不补造拆分。官方测试内部耗时 164.77 s，外层测试过程 182.35 s。

原始 `retrieval_process.json` 的 stdout 报告估算 Token 4968；持久化 `retrieval_d_plus.json` 的 Context Ledger 记录 4943 Token、12 个保留条目。现有记录没有保存这一差异的唯一归因，因此两个值分栏保留，且都不当作 API Usage。第一轮实际 Prompt 为 16840 字符；第二轮为 17395 字符，两者相差 555 字符。

## 19. 成功原因的证据边界

可以确认的事实：

1. 第一轮没有源码 Patch，修改落在 8 个 SVG。
2. 第一轮归因为 RETRIEVAL_GAP，置信度 0.62。
3. 决策要求 REVISE_PATCH，并保留现有证据。
4. 第二轮复用同一份 initial/retrieval_d_plus.json。
5. 没有补充检索。
6. 第二轮在硬超时前产生源码修改。
7. 官方评测使用两文件 Patch 与三文件 workspace。
8. 官方 F2P 7/7，P2P 89 项、0 回归。

不能确认的因果关系：

- 不能确认某个检索候选单独导致成功；
- 不能确认未进入 Evidence Pack 的候选完全无关；
- 不能确认“补充检索”是成功原因，因为实际没有发生；
- 不能把 SVG 变更视为有效源码修复；
- 不能把两文件落盘 Patch 单独视为已认证成功。

更稳妥的展示结论是：第一轮反馈纠正了补丁作用域，第二轮在既有证据上修改 Text、Agg 与 Cairo 状态链，最终三文件 workspace 通过官方测试。这里能解释的是实际状态链和测试结果，不能给单条检索证据分配因果权重。

## 20. 原始与整理证据

原始 D+ 记录：

~~~text
results/repair/d_plus/dplus-20261217/runs/matplotlib__matplotlib-25775/S23-D+/
~~~

关键附件：

- [matplotlib_official_result.json](artifacts/matplotlib_official_result.json)
- [matplotlib_tests_official.log](artifacts/matplotlib_tests_official.log)
- [matplotlib_exact_rrf.json](artifacts/matplotlib_exact_rrf.json)
- [matplotlib_rrf_audit.json](artifacts/matplotlib_rrf_audit.json)
- [matplotlib_file_ranking_reconstruction.json](artifacts/matplotlib_file_ranking_reconstruction.json)
- [call_graph_matplotlib.md](artifacts/call_graph_matplotlib.md)
- [ppt_metrics.json](artifacts/ppt_metrics.json)
