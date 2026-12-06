# 前端底座组件

2026-12-05：此批只实现共享层和外壳，业务页面布局另行迁移。所有组件直接从同名文件导入。

| 组件 | 接口与使用约定 |
| --- | --- |
| `PageHead` | `title: ReactNode`、`description?: string`（视觉最多一行，完整内容保留title）、`actions?: ReactNode`。一级标题28px。 |
| `Card` | 标准div属性；白底、1px边线、12px圆角、24px内距。只包一件事，不嵌套Card。 |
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
| `HomeIntro` | `onComplete: () => void`；每次整页加载首页播一次像素鹿头入场（鹿头弹出→光晕→字标→路线→奔跑的小鹿→不迷路），站内返回不播。完成前同步写`document.documentElement.dataset.homeIntro = "played"`再调`onComplete`，首页据此做一次卡片入场；减少动态效果时不播。调用方负责挂载时机（`HomePage` 挂一次）。 |
| `MotionProvider` | `children`；入口已包裹一次。`LazyMotion(domAnimation, strict)`与`MotionConfig reducedMotion="user"`；后续动画使用`motion/react-m`，拖拽按需加载domMax。 |

Menu用portal挂到body，固定定位，超出底边时向上展开；Esc和选择操作关闭后恢复触发器焦点，Tab走到触发器后面的控件，上下/Home/End导航并跳过禁用项。鼠标展开使用CSS透明度和0.95缩放，键盘不加过渡，减少动态效果时无缩放。账号菜单暂留原实现，以保持“Enter打开、一次Tab到退出登录”的现有契约。

全局令牌在`app/styles.css`：`--font-xs/sm/md/lg/xl/2xl/3xl`、`--weight-*`、`--leading-*`、`--space-1/2/3/4/6/8/12/16`、`--radius-sm/默认/lg/xl`、`--duration-*`、`--ease-out/in-out`。松绿色阶共享OKLCH色相与色度。旧模块颜色变量保留为兼容别名，页面内硬编码由下一批处理。

栅格：`.layout-grid`提供12列、24px列距；子项默认跨12列，通过模块CSS指定`grid-column: span N`。正文最大内容1280px，两侧边距至少32px；≤560px时顶栏和标签行使用16px边距以容纳控件，正文和页脚仍保留32px。顶栏主行60px，标签行40px；若连接失败，另加状态行避免窄屏挤出。滚动padding为60px，正文焦点另留标签行的余量。

`assets/fonts/README.md`记录展示字的来源、改名、许可和复现命令。得意黑子集只含固定字标「研路不迷路」、首页问候语和品牌字标用到的字，不用于动态用户名或普通标题。

浏览器回归：先在frontend运行`npm run dev -- --port 18131`，再从仓库根用挂载卷Python运行`frontend/tests/foundation_browser.py`。只使用`tests/foundation/`的测试页面，不进入生产构建入口；检查菜单键盘与portal、原生select、减少动态效果、短加载无闪现、长加载最短显示及两个视口。截图默认写忽略的`var/design-refs/redesign/shots/foundation/`，可设`BAOYAN_UI_PROOF_ROOT`。

本批新增标题映射回归可运行`npm run test:foundation`。浏览器若缺少系统共享库，应在挂载卷准备依赖并显式传入`LD_LIBRARY_PATH`；字体缓存通过`FONTCONFIG_FILE`指向挂载卷，不安装到容器本地可写层。测试预览只用18130–18139端口。
