# 前端底座组件

全站采用「松绿校园」。公共首页显示示例，登录后的工作台和业务页面使用当前账号的数据。组件直接从同名文件导入。

| 组件 | 接口与使用约定 |
| --- | --- |
| `PageHead` | `title: ReactNode`、`description?: string`、`actions?: ReactNode`。模块标题用中文衬线，桌面36px、手机28px。副标题可换行，动作区在窄屏换行。 |
| `Card` | 标准div属性；白底、1px边线、8px圆角、24px内距。单个候选、表单或操作面板可以使用。连续的申请记录使用列表分隔线。 |
| `EmptyState` | 必填`title`、`description`、`action: ReactNode`；action提供明确下一步。 |
| `ErrorState` | 同EmptyState；说明原因，action提供恢复操作；`role="alert"`。 |
| `Skeleton` | `width?`、`height?`（CSS长度）、`className?`；静态、`aria-hidden`；由父区块提供加载说明。 |
| `Loading` | `active?`（默认true）、`label?`（默认正在加载）、`className?`、`onVisibilityChange?`。持续挂载，以active切换等待；400ms后出现，实际出现后至少保留400ms。不要用条件挂载提前卸载。 |
| `LoadingBoundary` | `children`；替代路由Suspense，独立保留Loading直到最短展示期结束，然后显示已就绪内容。缓存命中的页面直接显示。边界从实际显示起保证最短400ms，不人为延迟模块导入。 |
| `Menu` | 必填`label`（触发器与菜单名称）、`items`；可选`trigger: ReactNode`、`className`、`align: 'start'\|'end'`。item是`{id,label,onSelect?,to?,disabled?}`，to为站内路由。不是表单选择器。 |
| `PixelGrid` | `frame`、`size`、`offsetX?`、`offsetY?`、`className?`、`style?`、`children?`；把`fawnArt`里的一帧像素画进正方形SVG（每个色块一条path，整数网格）。`PixelFrame`导出同一帧的`<g>`，供已有viewBox复用。`aria-hidden`。 |
| `BrandMark` | `size?`（默认24）、`className?`；桌宠那只像素小鹿的头像，取自`fawnArt`的`head`帧。`aria-hidden`。 |
| `BrandIdentity` | 无参数；BrandMark+「研路」展示字体+系统字体AI。链接语义由外层负责。 |
| `DeerSprite` | `pose?: 'idle'\|'walk'\|'run'\|'sleep'\|'jump'\|'map'`、`facing?: 'left'\|'right'`、`paused?`、`size?`（默认32）、`className?`。像素帧动画（`fawnArt`，40×40）；`paused`或减少动态效果时冻结为站立（睡姿保留），并输出`data-pose`/`data-facing`/`data-paused`。 |
| `MotionProvider` | `children`；入口已包裹一次。`LazyMotion(domAnimation, strict)`与`MotionConfig reducedMotion="user"`；后续动画使用`motion/react-m`，拖拽按需加载domMax。 |

Menu用portal挂到body，固定定位，超出底边时向上展开；Esc和选择操作关闭后恢复触发器焦点，Tab走到触发器后面的控件，上下/Home/End导航并跳过禁用项。鼠标展开使用CSS透明度和0.95缩放，键盘不加过渡，减少动态效果时无缩放。账号菜单暂留原实现，以保持“Enter打开、一次Tab到退出登录”的现有契约。

样稿色在 `app/styles.css`。主操作用松绿 `--brand-600`（#174c3b），正文用 `--ink`（#152e26），次要文字用 `--muted`（#51675d）。页面用 `--bg`（#f6f8f3），表单和文稿保持白色。浅黄绿 `--campus-sun`（#e4eeb1）用于深底重点提示。截止和错误保留不同的语义色，并用文字标明原因。

业务页标题使用 `--font-editorial`，正文、数字、控件沿用系统中文字体。导师比较保持横向字段对齐，问卷只滚动当前题目，文档编辑器的外框与实际导出纸张分别设置样式。问卷内嵌文档由 `originalDocument` 取得相同的根变量。

栅格 `.layout-grid` 提供12列、24px列距。内容最大1280px，桌面边距32px，≤560px时边距16px。长院系名和文案可以换行，比较表可在自己的容器内水平滚动。编辑预览的纸张和幻灯片使用固定比例。

`assets/fonts/README.md`记录展示字的来源、改名、许可和复现命令。得意黑子集只含固定字标「研路不迷路」、首页问候语和品牌字标用到的字，不用于动态用户名或普通标题。

浏览器回归：先在frontend运行`npm run dev -- --port 18131`，再从仓库根用挂载卷Python运行`frontend/tests/foundation_browser.py`。只使用`tests/foundation/`的测试页面，不进入生产构建入口；检查菜单键盘与portal、原生select、减少动态效果、短加载无闪现、长加载最短显示及两个视口。截图默认写忽略的`var/design-refs/redesign/shots/foundation/`，可设`BAOYAN_UI_PROOF_ROOT`。

本批新增标题映射回归可运行`npm run test:foundation`。浏览器若缺少系统共享库，应在挂载卷准备依赖并显式传入`LD_LIBRARY_PATH`；字体缓存通过`FONTCONFIG_FILE`指向挂载卷，不安装到容器本地可写层。测试预览只用18130–18139端口。
