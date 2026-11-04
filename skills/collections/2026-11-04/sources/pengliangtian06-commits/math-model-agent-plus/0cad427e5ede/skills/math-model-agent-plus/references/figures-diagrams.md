# 数据图与概念图

## 图表合同

生成图前先回答：这张图支持哪个具体结论、读者需要比较什么、使用哪份真实数据、由哪个脚本生成、放在哪个章节。不能回答时不生成。

每张正式图在 `figures/manifest.json` 中记录：

```json
{
  "id": "fig-q1-convergence",
  "kind": "data",
  "files": [
    "figures/fig-q1-convergence.pdf",
    "figures/fig-q1-convergence.svg",
    "figures/fig-q1-convergence.png"
  ],
  "source_data": ["results/q1_history.csv"],
  "generator": "code/plot_q1.py",
  "caption": "Objective convergence across iterations.",
  "target_section": "Problem 1 results",
  "qa_record": "figures/fig-q1-convergence.qa.json",
  "synthetic": false
}
```

路径相对项目根目录；源数据、生成脚本和图文件必须存在。正式模式要求 `synthetic: false`。测试模式生成的资产应隔离在临时目录，不能混入 manifest。

对应的 `qa_record` 必须绑定当前文件，而不是只记录人工布尔声明：

```json
{
  "schema_version": "1.0",
  "figure_id": "fig-q1-convergence",
  "synthetic": false,
  "generator_sha256": "<code/plot_q1.py 的 SHA-256>",
  "source_sha256": {
    "results/q1_history.csv": "<源数据 SHA-256>"
  },
  "output_sha256": {
    "figures/fig-q1-convergence.pdf": "<PDF SHA-256>",
    "figures/fig-q1-convergence.svg": "<SVG SHA-256>",
    "figures/fig-q1-convergence.png": "<PNG SHA-256>"
  },
  "visual_inspection": "pass"
}
```

键名必须与 manifest 中的项目相对路径逐字一致，生成器产生的每个输出也必须全部进入 manifest。重跑生成脚本或修改源数据后，重新生成哈希并再次做视觉检查；旧 QA 不可沿用。

## 类型选择

- 预测：真实值-预测值、残差、误差分布、校准、区间覆盖、滚动验证。
- 优化：收敛、资源利用、约束松弛、方案比较、Pareto 前沿。
- 评价：排序与区间、分项贡献、权重敏感性、相关结构。雷达图只用于少量同量纲标准化指标。
- 仿真：状态轨迹、稳态/收敛、情景带、不确定性分布。
- 空间/网络：真实几何或拓扑上的路径、流量、覆盖与瓶颈；说明坐标和图例。

避免用柱状图隐藏分布，也不要用双轴图制造关系。颜色不能成为唯一区分方式；顺序、线型、标记和直接标签应协同表达。

## 统计图最低信息

坐标轴含变量和单位，图例定义组别，caption 定义数据范围、样本量/分析单位、汇总量、误差条或区间、模型/检验和重要缩写。不要只放星号；统计结论需能回到结果台账或源数据。

## 数据图与概念图边界

- 数据图由程序从真实结果生成，优先保存矢量 PDF；复杂栅格内容同时保留足够分辨率版本。
- 概念图只展示真实的数据流、算法流程、模型结构或变量关系，不承载计算结果。
- DrawIO 仅在概念关系难以用正文清楚表达时使用。保留 `.drawio` 源文件并导出 PDF；缺少 DrawIO 时记录降级，不伪造已导出状态。
- 不要求固定数量的图，也不强制路线图。每张图必须降低理解成本或支持结果判断。

## 版式与导出

图内不放论文式大标题，标题交给 caption。语言与论文一致；同类图共享字体、色彩、线宽、图例和数值格式。最终尺寸下检查文字、最长标签、线型和符号仍可辨认。

正式图优先 PDF/SVG 等矢量输出；包含照片或稠密栅格时使用无损或高质量栅格。裁去多余空白，但保留完整标签。不要依赖本机私有字体；缺字时切换可嵌入字体并重新导出。

## QA

对每张图运行 `validate_figure.py`，再进行视觉检查：非空、无裁切、无重叠、无乱码、颜色可辨、caption 与内容一致、图中数值与台账一致。失败时修源数据或生成脚本并重跑，禁止只编辑导出文件遮盖错误。

`reports/FIGURE_REPORT.md` 记录图 ID、支持的主张、数据源、生成命令、验证结果、目标章节和未生成图的原因。
