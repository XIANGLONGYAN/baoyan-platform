# 研路展示字体

`yanlu-display.woff2`是官方得意黑v2.0.1的修改子集，仅含固定品牌用字「研路不迷路」和首页问候语「夜深了／早上好／中午好／下午好／晚上好」。
内部名称及CSS别名均为`Yanlu Display`，保留原版权及OFL1.1许可（见OFL.txt）。
原作者：atelierAnchor，https://atelier-anchor.com/。
来源：https://github.com/atelier-anchor/smiley-sans/releases/tag/v2.0.1 。

复现：在挂载卷环境安装`fonttools[woff]==4.69.1`，运行
`python frontend/scripts/subset-brand-font.py <官方v2.0.1.zip路径>`。

- 「研路」用于`.brand-wordmark`（`styles.css` 的 @font-face 以 unicode-range 限定）。
- 「不迷路」用于首页开场 `HomeIntro`，由该组件自己的 `@font-face`（`Yanlu Intro`）加载同一文件。

不用于动态用户名、正文或普通页面标题。新增固定展示用字时应重新生成子集；不加入尚未确定的文案。
