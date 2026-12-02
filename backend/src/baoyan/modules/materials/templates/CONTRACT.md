# 文件模板约定（A、B、C 三方共用，改动须经 Claude）

模板库的模板是**真正的文件**：Word 简历（docx）、LaTeX 简历（zip）、PPT（pptx）。
- AI 生成的内容结构不变：简历是 `ResumeContent`，PPT 是 `PptContent`。
- 模板只决定排版。
- 旧的代码模板（`classic`、`modern`、`ppt-classic`、`ppt-modern`）照常使用。

## 1. 目录
每套模板一个目录：`backend/src/baoyan/modules/materials/templates/<模板编号>/`。
- 编号格式 `^[a-z0-9]+(-[a-z0-9]+){1,5}$`，按类型加前缀：`resume-`、`latex-`、`ppt-`。
- 编号不能与旧模板重名：`classic`、`modern`、`ppt-classic`、`ppt-modern`。

| 文件 | Word 简历 | LaTeX 简历 | PPT | 说明 |
|---|---|---|---|---|
| `meta.json` | 必需 | 必需 | 必需 | 见第 2 节 |
| `template.docx` | 必需 | — | — | 带 docxtpl 标记，供 AI 填充，不给用户下载 |
| `sample.docx` | 必需 | — | — | 用示例内容填好的文件，供用户下载 |
| `template.pptx` | — | — | 必需 | 7 张示例页，既供填充，也直接给用户下载 |
| `latex.zip` | — | 必需 | — | 给用户下载，内含 LICENSE |
| `thumbnail.png` | 必需 | 必需 | 必需 | 宽 480px，第一页 |
| `preview-1.png` … `preview-N.png` | 必需 | 必需 | 必需 | 宽 1240px，最多 7 张：简历每页一张，PPT 每种版式一张 |

- 所有文件都要提交进 Git，不能被 `.gitignore` 忽略，否则不会被打进 wheel。
- 缩略图和预览图由生成脚本用 LibreOffice 渲染示例内容得到。LaTeX 的预览图由 Claude 用 PDF 渲染。

## 2. meta.json
```json
{
  "id": "resume-cn-classic",
  "kind": "resume_docx",
  "name": "中文单栏·经典",
  "language": "zh",
  "tags": ["单栏"],
  "photo": false,
  "order": 10,
  "pages": 1,
  "license": {"name": "原创", "source": "", "file": ""}
}
```
- `kind` 取 `resume_docx` | `resume_latex` | `ppt`。
- `language` 取 `zh` | `en`。
- `tags` 只能从以下取值：`单栏`、`双栏`、`带照片`、`学术`、`英文`、`简约`、`彩色`、`深色`。
- `pages` 是预览图张数。
- `license.name` 原创模板写「原创」；第三方模板写许可证名称，`source` 填原仓库地址，`file` 填 zip 里许可证文件的路径。
- 名称最多 12 个字。页面上不显示说明文字。

## 3. Word 简历：docxtpl 上下文
`templates/context.py` 的 `resume_context(content, language)` 把 `ResumeContent` 转成下面的字典。模板里只能用这些名字：

```
name, phone, email, intent           字符串，可能为空
contacts                             [str]：电话、邮箱、「意向：…」，空的已去掉
extra_lines                          [str]：基本信息下的补充行
has_photo, photo                     photo 由填充引擎放入 docxtpl InlineImage；没有照片时 has_photo 为 False
sections: [                          已去掉没有内容的分节和条目
  { kind, title,                     title 已按语言给出默认标题
    row,                             True 表示「论文、获奖」这类单行条目
    entries: [
      { title, subtitle, meta, start, end, dates,      dates 形如「2023.09 – 2027.06」，可能为空
        pairs: [{label, value, text}],                 text = 「标签：内容」
        bullets: [str] } ] } ]
language                             zh | en
```

- 渲染时开启 `autoescape=True`，所以模板里不要用 `|safe`。
- 字段可能为空，空值不能留下多余的标点、空行或空表格行，用 `{% if %}` 包起来。
- 每个分节和条目用 docxtpl 的段落循环 `{%p for … %}`，或表格行循环 `{%tr for … %}`。
- 单栏模板必须能装下示例内容，并能自然延伸到第二页（不固定页数）。
- **照片**：带照片的模板留一个约 25mm × 35mm 的照片位。有照片时显示 `{{ photo }}`，没有时显示一个细边框的空框，框里不写字。
- **字体**：中文用「微软雅黑」（eastAsia），西文用「Arial」。服务器和本机用思源黑体近似显示。不使用别的字体。
- **纸张**：A4，页边距 15～20mm。

## 4. PPT：示例页与文本框名称
- `template.pptx` 为 16:9（13.333in × 7.5in），恰好 7 张示例页，顺序固定：

| 顺序 | 版式名 | 必需的文本框 | 可选的文本框 |
|---|---|---|---|
| 1 | `cover` | `title`、`subtitle` | — |
| 2 | `agenda` | `title`、`body` | — |
| 3 | `section` | `title` | `number` |
| 4 | `bullets` | `title`、`body` | — |
| 5 | `two_column` | `title`、`left`、`right` | — |
| 6 | `timeline` | `title`、`body` | — |
| 7 | `closing` | `title`、`subtitle` | — |

- 文本框靠 shape 名称（`shape.name`）识别，名称必须与上表完全一致。其余形状只是装饰，填充时原样复制，不能取名为上表里的名字。
- **填充规则**：
  - 引擎为每一页内容复制对应版式的示例页，替换有名字的文本框里的文字，最后删掉 7 张示例页。
  - `body`、`left`、`right`、`subtitle` 里，每条要点一段，沿用示例中第一段的段落和字体格式（项目符号、缩进、颜色）。
  - `number` 填两位序号（01、02…）。
  - 讲稿写进备注。
  - 字号由引擎按文本框大小计算：从示例字号开始往下缩，正文不小于 14pt，标题不小于 20pt；还装不下就报 `PPT_LAYOUT_OVERFLOW`。所以文本框要留足空间。
- **各版式的内容来源**：
  - `cover`：subtitle 是要点，通常 1～3 行，如「张同学 · 示例大学 计算机科学与技术」。
  - `agenda`：body 是目录各项。
  - `two_column`：要点前一半进 left，后一半进 right。
  - `timeline`：body 每段形如「2024.07 – 2024.09　某项经历」。
  - `closing`：title 如「谢谢各位老师」。
- **样式**：
  - 不放图片文件，只用形状、线条、色块，文件保持在 1MB 以内。
  - 不放真实学校的校徽或名称。
  - 中文字体用「微软雅黑」。
- **示例页的文字**：直接用 `_samples/ppt-zh.json` 对应版式的内容，这样用户下载后看到的就是一套完整的示例。

## 5. 示例内容
- `_samples/resume-zh.json`、`_samples/resume-en.json`：`ResumeContent`。
- `_samples/ppt-zh.json`：`PptContent`，7 页，依次对应 7 种版式。
- 全部为虚构内容，不涉及真实个人和学校。
- 渲染预览图时，带照片的模板用 `_samples/photo.png` 作为示例照片。这是一个灰色剪影，由 B 生成并提交。
