# 研路展示字体

`desk-heading.woff2` 为申请书桌首页使用的 Noto Sans SC ExtraBold 中文子集，通过 Google Fonts CSS2 的 `Noto Sans SC:wght@800` 与 `text` 参数生成，仅用于品牌标题和「最靠谱的保研搭子」。[来源](https://github.com/google/fonts/tree/main/ofl/notosanssc)和[随站点发布的 OFL](../../../public/assets/licenses/noto-sans-sc.txt)。

`paper-headings.woff2` 是纸页研习业务页使用的 Noto Serif SC SemiBold 补充子集，21,936 字节。与下方主字体相同，来自 Google Fonts 的 `Noto Serif SC:wght@600` WOFF2 响应，按固定标题取字。用于补齐「发现导师」「匹配比较」「消息速递」「入门问卷」「申请日历」等标题，采用同一份 OFL 许可。

`campus-heading.woff2` 是 Noto Serif SC SemiBold 的 208 字子集，覆盖松绿校园首页的正式标题和模块文案、工作台鼓励语、签面和业务页的固定标题。由 Google Fonts CSS2 接口的 `Noto Serif SC:wght@600`、`text` 参数、WOFF2 响应生成，38,844 字节。来源与许可见 [Google Fonts](https://github.com/google/fonts/tree/main/ofl/notoserifsc) 和 [随站点发布的 OFL](../../../public/assets/licenses/noto-serif-sc.txt)。该字体由本站分发，打开页面无需访问字体服务。动态内容中超出子集的字回退到本机宋体。

`yanlu-display.woff2`是官方得意黑v2.0.1的修改子集，仅含固定品牌用字「研路不迷路」和首页问候语「夜深了／早上好／中午好／下午好／晚上好」。
内部名称及CSS别名均为`Yanlu Display`，保留原版权及OFL1.1许可（见OFL.txt）。
原作者：atelierAnchor，https://atelier-anchor.com/。
来源：https://github.com/atelier-anchor/smiley-sans/releases/tag/v2.0.1 。

复现：在挂载卷环境安装`fonttools[woff]==4.69.1`，运行
`python frontend/scripts/subset-brand-font.py <官方v2.0.1.zip路径>`。

- 「研路」用于`.brand-wordmark`（`styles.css` 的 @font-face 以 unicode-range 限定）。
- 「不迷路」用于首页开场 `HomeIntro`，由该组件自己的 `@font-face`（`Yanlu Intro`）加载同一文件。

不用于动态用户名、正文或普通页面标题。新增固定展示用字时应重新生成子集；不加入尚未确定的文案。
