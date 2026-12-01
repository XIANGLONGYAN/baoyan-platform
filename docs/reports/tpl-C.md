# 执行 Agent C：PPT 模板交付报告

日期：2026-12-02。分支：`feat/template-ppt`，基线：`abddb48994`。

## 提交

- `d4d8e01500`：四套原创 PPT 的生成脚本、字体映射、LibreOffice 转换和预览渲染。
- `1cbd981012`：四套模板、元数据、4 张缩略图与 28 张预览图。
- `add908a3a2`：转换后逐段核对文字，移除不适合引擎复制的固定页码，成功后才替换正式文件。
- `6a944c8169`：独立于填充引擎的文件约定测试、真实 PDF 回读和正文容量测试。
- `68453e1e1b`：交付报告、重建命令、设计取舍及验证证据。

## 已实现

学术蓝、简约白、深色、清新绿各一套，每套恰好 7 页，依次为 `cover`、`agenda`、`section`、`bullets`、`two_column`、`timeline`、`closing`。全部文字和讲稿来自约定的虚构中文样本；双栏前两条在左、后两条在右，章节号为 `01`。

有名字的框全部使用普通文本框；名称不重复，关闭自动调整、开启换行、顶端对齐。段落属性含项目符号或自动编号及完整首段样式，字体同时设置 latin/ea。所有 XML 字体均为微软雅黑，不含图片、外部链接或真实学校标志。最终 PPTX 分别为 47,563 / 47,165 / 47,281 / 47,782 字节。

`scripts/templates/build_ppt.py` 一条命令重建全部文件。使用 `$BAOYAN_SOFFICE`、独立配置目录和临时 fontconfig，将微软雅黑映射到 Noto Sans CJK SC；字体缓存、PDF 和配置均写入挂载卷。转换超时或中断会结束本次独立转换进程组。转换后核对每段文字，生成宽 480 的缩略图和宽 1240 的预览图；成功后才发布文件。

重建命令（仓库根目录）：

```bash
source /volume/pt-dev/users/yxiang03/.config/dev-persistent-env.sh
export TMPDIR=/volume/pt-dev/users/yxiang03/tmp/tpl-C
export TMP="$TMPDIR" TEMP="$TMPDIR"
export BAOYAN_SOFFICE=/volume/pt-dev/users/yxiang03/tools/libreoffice/soffice
/volume/pt-dev/users/yxiang03/code/baoyan-wt/r2-fix/backend/.venv/bin/python scripts/templates/build_ppt.py
```

新增接口：无。未修改 A/B 文件、公共约定、API 或前端。

## 验证

- 已用最终脚本完整重建四套文件，转换均为 7 页 PDF，逐段文字核对通过；日志 `/volume/pt-dev/users/yxiang03/tmp/tpl-C/build-verified.log`。
- 模板专项与原有 `test_ppt.py` 合计 30 项通过；日志 `/volume/pt-dev/users/yxiang03/tmp/tpl-C/ppt-final.log`。专项复查版另一次 16 项通过，日志 `template-reviewed.log`。最终删除固定页码后的版本随完整后端测试复验，专项 16 项通过（97.20 秒），原有 PPT 14 项也通过。
- 已逐页查看最终 28 张预览，检查封面、留白、层次、中文换行、双栏、时间线、圆角及深色对比度；容量样本以 18pt 放下 6 条各 30 字正文。
- 动态公告浏览器测试首轮因本机 Chromium 沙箱不可用失败；使用任务指定的 `no_sandbox.py` 包装器复验后 9 项全部通过（204.11 秒），日志 `/volume/pt-dev/users/yxiang03/tmp/tpl-C/browser-retry.log`。未修改业务代码或仓库浏览器安全配置。
- 完整后端共 123 个测试文件、1554 项。按文件执行首轮为 1544 通过、9 失败、1 跳过：其中浏览器 7 项按上述本机包装器复验通过；另 2 项是测试临时路径过长触发 `AF_UNIX path too long`，改用挂载卷短目录复验 2 项通过（133.29 秒，`unix-retry.log`）。修正测试环境后，1553 项通过；1 项部署冒烟检查仍有环境阻碍：首轮因 PATH 无系统 LibreOffice 跳过，将免安装版加入 PATH 后补跑，因缺少 `fc-list` 命令失败（47.41 秒，`office-smoke.log`）。遵守“不新增依赖”约束，未安装 fontconfig 或修改非 C 文件；不报告完整后端全部通过。
- 全量日志及逐文件退出码：`/volume/pt-dev/users/yxiang03/tmp/tpl-C/full-shards/`。串行首轮 68 项通过后因速度主动中断（22 分 50 秒），后按文件先 8、再 16 个进程执行；完成文件保留结果，未完成文件重跑，调整后的剩余 108 文件耗时 1093.10 秒。日志进度分母为该轮剩余文件数，最终以 `results.json` 的 123 条唯一文件记录为准。未运行真实模型或外部账号操作。

## 图片路径

共同前缀：`backend/src/baoyan/modules/materials/templates/`。各目录内均有 `thumbnail.png` 和 `preview-1.png` 至 `preview-7.png`：

- 学术蓝：`ppt-academic-blue/preview-1.png` … `preview-7.png`。
- 简约白：`ppt-minimal-white/preview-1.png` … `preview-7.png`。
- 深色：`ppt-dark/preview-1.png` … `preview-7.png`。
- 清新绿：`ppt-fresh-green/preview-1.png` … `preview-7.png`。

逐套联系表：`/volume/pt-dev/users/yxiang03/tmp/tpl-C/ppt-<academic-blue|minimal-white|dark|fresh-green>-contact.png`；容量检查图：同目录 `stress-academic.png`。本任务不涉及网页改动，没有网页截图。

## 代负责人做的决定与取舍

- 四套时间线均用纵向轴线，节点使用段落项目符号，避免替换不同条数后遗留固定节点；按说明允许的纵向方案实现。
- 目录用真正的自动编号，首段样式可直接交给 A 复制。简约白仅在小色块、项目标记与编号上使用墨绿。
- 学术蓝封面标题用 36pt、加宽文本框，保留左侧约 40% 的色块，避免示例标题末字单独换行。其他规定封面字号为 40pt。
- 移除静态页码：引擎原样复制装饰，固定页码会在实际生成的稿件中失真。保留页脚细线，不新增公共框名或修改约定。
- 装饰图形显式关闭 Office 主题阴影，保持克制的平面效果；删除 python-pptx 默认包内无关 JPEG 缩略图。
- 本机拥塞时转换超时设为 180 秒；这是离线资产脚本，不改变 A 负责的线上转换限时。

## 未做事项与兼容性边界

- 未推送、开 PR、合并或部署，按分工留给负责人集成；未实现 A 的引擎、页面、下载和 CI，也未触碰 Word/LaTeX。
- 未在真实 Microsoft PowerPoint 中打开验收，本机仅有 LibreOffice。微软雅黑与 Noto 的英文/数字宽度、基线、项目符号和自动编号间距可能略有差异；圆角、抗锯齿及细线显示也可能不同。最终文件保留普通形状与可编辑文本，预览以实际 LibreOffice 转换生成。
- 完整后端的部署冒烟检查未通过：本机缺少 `fc-list`，需负责人在具备系统 LibreOffice/fontconfig 的 CI/服务器复验。C 交付的四套模板真实转换与回读已通过。
- 未新增依赖、安装环境、调用 GPU 或真实模型；临时产物全部保留在任务挂载卷目录。
