# Agent B：Word 简历模板交付报告

2026-12-02，工作树 `tpl-word`，分支 `feat/template-word`，基线 `abddb48994`。仅制作 B 的 Word 文件、生成脚本、专项测试及本报告；未推送、开 PR、合并或部署。

## 实现与接口

- 完成经典、带照片、双栏、学术、简约彩条、英文 CV 六套原创模板。每套包含 `template.docx`、`sample.docx`、`meta.json`、480px 缩略图和 1240px 预览图；六套示例实际均为 A4 单页，`pages=1`。
- 统一使用现有 `resume_context()`、docxtpl 段落循环和 `autoescape=True`，支持空内容、稀疏字段、长内容跨页及特殊字符；不更改合同或公共上下文。
- 用 Pillow 绘制 300×400 灰色剪影，位于 `backend/src/baoyan/modules/materials/templates/_samples/photo.png`。带照片模板有照片时显示图片，无照片时保留无文字细框。
- 新增 `scripts/templates/build_resume_docx.py`，默认一条命令重建全部六套；支持 `--only`、`--font-dir`、`--timeout`。每次构建创建独立 LibreOffice 配置和 Fontconfig 缓存，微软雅黑/Arial 映射至 Noto Sans CJK SC，转换后由 pypdfium2 生成预览。超时或中断清理本脚本启动的转换进程组。
- **新 HTTP 接口：无。** 公共注册、下载、填充、网页和 CI 由 A 负责，本分支没有修改 A/C 文件。

## 预览路径

以下路径相对仓库根目录，均已实际打开检查；同目录 `thumbnail.png` 是对应缩略图。

| 模板 | 预览图 |
| --- | --- |
| 中文单栏·经典 | `backend/src/baoyan/modules/materials/templates/resume-cn-classic/preview-1.png` |
| 中文单栏·带照片 | `backend/src/baoyan/modules/materials/templates/resume-cn-photo/preview-1.png` |
| 中文双栏 | `backend/src/baoyan/modules/materials/templates/resume-cn-sidebar/preview-1.png` |
| 中文学术型 | `backend/src/baoyan/modules/materials/templates/resume-cn-academic/preview-1.png` |
| 中文简约彩条 | `backend/src/baoyan/modules/materials/templates/resume-cn-accent/preview-1.png` |
| 英文 CV | `backend/src/baoyan/modules/materials/templates/resume-en-cv/preview-1.png` |

未改网页，无浏览器页面截图。预览来自实际 LibreOffice PDF，不是设计稿或手绘截图。六套最终缩略图总览另存于挂载卷 `/volume/pt-dev/users/yxiang03/tmp/tpl-B/review-six-final.png`，已实际查看。

## 代负责人作出的决定与兼容取舍

1. 中文正文 10.5pt，学术正文 10pt，统一 18mm 页边距。禁用中文文档网格，并将正文基线设为字号约 1.15 倍的磅值，避免 Noto 替代字体在 LibreOffice 下把单页示例撑成两页。
2. 超长论文、获奖和标题允许在同一段落内换行；保留全部字段和字号，不裁切或缩字。日期用右对齐制表位；英文日期内部使用不换行空格，整段日期可能移至下一行右端。双栏的技能和获奖保持输入顺序，左栏 60mm，整行表格允许跨页。
3. 学术模板右上方直接显示意向内容，联系方式只列电话、邮箱，避免重复意向；英文技能标签使用英文冒号，示例正文没有中文字符。英文原始示例的全角空格是空白，原样保留。
4. 清理 python-docx 自带的字体表、主题、未使用样式、编号符号和公式默认字体，所有字体声明仅保留微软雅黑和 Arial。
5. 实测 LibreOffice 会为 docxtpl 未声明距离的内嵌照片增加约 9pt 左侧距离。生成脚本在示例中明确写入 `wp:inline` 的 `distT/distB/distL/distR=0`，照片位仍为 25×35mm。**A 集成时应对运行时填充产生的内嵌照片同样设置这四个距离为零**；这项是填充后文档归一化，不改 `resume_context()` 或合同，也不使用 `safe` 绕过转义。
6. 本机高负载时曾出现 120 秒离线转换超时，构建提供显式 `--timeout 300`，转换专项等待上限为 300 秒；未改 A 的服务端转换限时或队列策略。

LibreOffice 与 Word 在替代字体的西文宽度、换行、分页、细线及表格跨页处仍可能不同。本轮验证 LibreOffice 实际导出，没有可用的 Microsoft Word，未宣称完成 Word 实机验证。

## 验证与提交

- 提交：`9b127353cc`（六套生成器）、`f7de11e330`（照片零边距兼容）、`945d748169`（六套文件、预览及专项测试）、`69c9f46397`（阶段报告）、`1abe7b1fdc`（学术姓名行高）。最终产物同步和回归结果另行提交。
- 按最终脚本重新完整构建六套后，Word 专项整文件 **56 passed**（253.99 秒，`word-complete-final.log`）。涵盖元数据、必需文件、图片宽度/数量、A4/边距、中文/英文/空/稀疏/长/特殊字符、照片有无与零边距、双栏分流和全 XML 字体声明；六套示例姓名均可从 PDF 读回、实际页数与元数据一致，六套长内容均跨页且每节最后一个尾部标记均可读回。
- 现有 `test_resume_engine.py`、`test_resume_assist.py`：**72 passed**（726.38 秒，`resume.log`）。
- 完整后端回归：收尾时补齐实际结果，不将进行中的测试写成通过。
- 本机 Chromium 验证：使用共同说明指定的 `no_sandbox.py` 本地包装器，`test_information_search_browser.py` **9 passed**（127.70 秒，`browser-local.log`）。不改业务代码或 CI 沙箱设置；完整回归中的浏览器失败仍须对照最终失败详情确认。
- 部署转换自检在完整回归中因系统 PATH 没有 `soffice` 跳过；将便携版加入 PATH 后补跑，确认本机缺少 `fc-list`，在字体检查阶段失败（`office-smoke.log`）。按任务约束没有安装新工具或修改部署测试。该限制不影响本任务六套模板已通过的实际 PDF 转换检查。

日志均保存在挂载卷 `/volume/pt-dev/users/yxiang03/tmp/tpl-B/`，未调用模型、真实学生数据或 GPU。相对基线的完整变更审查与 `git diff --check` 未发现额外问题；生成文件全部受 Git 跟踪。

复现环境：先 source `/volume/pt-dev/users/yxiang03/.config/dev-persistent-env.sh`，将 `TMPDIR/TMP/TEMP` 指向上述任务目录，设置 `PYTHONPATH=<工作树>/backend/src:<工作树>/frontend/tests`、`BAOYAN_SOFFICE=/volume/pt-dev/users/yxiang03/tools/libreoffice/soffice`。使用现有 `/volume/pt-dev/users/yxiang03/code/baoyan-wt/r2-fix/backend/.venv/bin/python`；未安装依赖、未运行 uv、未使用或修改 `/opt/venv`。

```bash
python scripts/templates/build_resume_docx.py --timeout 300
python -m pytest backend/tests/test_template_files_word.py -q
python -m pytest backend/tests/test_resume*.py -q
python -m pytest backend/tests -q
```
