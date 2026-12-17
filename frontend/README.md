# 研路 AI 工作台前端

2026-12-14 预览分支沿用单张申请书桌。首页导航和演示入口从 `src/app/areas.ts` 读取工作台的模块名称和次序。演示案例完全虚构，公开首页不读取学生资料。问卷和画像共用 [核对对话](src/modules/profile-intake/ProfileReview.tsx)，必须与新增的画像核对接口、导师快照权限一起部署。
在平台连接中按名称关注公众号，打开原文后返回会自动重试一次。能看到原文就无需额外验证。如果返回时最新文章发生变更，用户可以重新按名称查找并关注。已核实的发布者不能被同名账号自动替换。

Windows 安装本机阅读器时，先在下载列表定位 ZIP 并全部解压。Edge 的扩展目录选择器只显示文件夹，选择含 manifest.json 的目录并保留。加载后在同一个浏览器的工作台标签页刷新并点击阅读器图标绑定。

收藏夹支持在卡片上选择“移到文件夹”、勾选批量移动或拖到侧栏。移动时可直接新建文件夹，整理与笔记需手动展开。运行 `frontend/tests/favorites-browser.py` 可用模拟收藏检查这些操作。

知乎回答和专栏可以直接打开原文。打开收藏或恢复旧页面不会自动读取知乎正文。已绑定阅读器的用户可在没有正文的收藏详情中点击“用本机补读”，如遇登录要求，确认原文可读后继续。小红书 `xhslink.cn` 和 `www.xhslink.cn` 的分享路径支持保存链接，不会由服务端跟随该短链抓取正文。

平台连接在小红书个人扫码服务报告 LOGIN_CHECK_UNAVAILABLE 且有本机登录入口时优先显示本机窗口，已有扫码会话保留。微信原文读取失败时，浏览器能看到文章即可返回，工作台重新读取一次。用户端可读不代表工作台已获得正文。

React + TypeScript + Vite 工作台，包含真实账号与个人资料保存。公开首页介绍五个模块的功能及资料如何复用，工作台呈现个人事项。画像在 `feat/profile-intake` 完整接入原版材料辅助、18题分支、学科目录、细分字段与五项DeepSeek能力，并保留账号草稿及确认版本；导师匹配另行接入，实际发布状态见project-state。小红书可创建采集或智能调研任务，查看进度、资料、总结、历史记录并停止任务；香港关键词采集已通过真实验收，11月4日DeepSeek总结与自主调研真实HTTPS验收通过，最新范围见project-state。详见[画像模块说明](../backend/src/baoyan/modules/profile_intake/README.md)。

个人资料第二轮使用履历卡片、目标与证明材料文件夹，交互、数据约束与浏览器验收见 [资料页说明](src/modules/profile/README.md)。当前分支的实现及验证不代表已上线。

## 页面与代码

未归档且有面试时间的申请可以从列表或项目详情进入 `/interview?application=…`。学生确认学校、北京时间和简历版本后，文字及视频练习共用一份会话记录。普通 `/interview` 与 `/interview/video` 保留各自的入口。参见 [面试说明](../backend/src/baoyan/modules/interview/README.md) 和 [浏览器回归](tests/application_practice_browser.py)。

每日打卡位于登录后的工作台（窄屏在合并消息区下方），实现位于 `src/modules/daily-checkin/`。使用实际后端生成类型，公共请求封装自动添加 `/web-api` 前缀；查询、点击打卡分别调用 `/daily-checkin/today` 与 `/daily-checkin`。失败可重试，切换账号清理私有缓存，零点和窗口恢复后刷新。服务端规则及发布验证边界见[模块说明](../backend/src/baoyan/modules/daily_checkin/README.md)。上线必须同步部署前后端并重启后端；只更新前端会导致新接口404。2026-11-22已本地查看桌面与375px窄屏，线上交互仍需发布后独立验收。

```text
src/
├── app/                       # 工作台布局、导航、首页与样式
├── modules/accounts/           # 注册登录、邮箱验证/重置、个人资料、会话边界
├── modules/profile-intake/     # 18类研究画像、导入、草稿、确认与历史版本
├── modules/xiaohongshu/        # 调研页面、请求与轮询、模块样式
│   └── api.generated.ts       # 从实际后端生成的类型，不能手改
├── shared/                    # 已复用的请求、弹窗、格式化工具
└── main.tsx                   # React、路由和查询缓存入口
```

路由：`/login`、`/register`、`/verify-email`、`/forgot-password`、`/reset-password` 为账号流程；`/` 公共介绍页、登录后 `/workspace` 工作台，`/profile` 个人资料，`/research` 新建调研，`/research/:taskId` 进度与结果。桌面顶栏和窄屏导航共用入口；新建需求暂存到当前浏览器标签页的 `sessionStorage`，任务结果保存在后端。登录使用 HttpOnly Cookie；浏览器代码不读取会话令牌，不保存模型密钥、MCP Cookie 或内部 API 令牌。退出、身份变化及会话失效会取消私有请求并清除查询缓存和草稿。个人资料保存到后端，不依赖浏览器存储。

页面通过 TanStack Query 管理服务端状态；活动任务轮询，结束后保留结果。`GET capabilities` 返回采集启用开关及模型配置格式检查，不代表模型可用性、MCP登录或worker健康。`collection_enabled=false` 时禁用采集与智能调研，首页和表单均提示未启用；后端同样拒绝新任务。采集启用但缺少模型时，仅允许不总结的关键词采集。

## 当前云端内测

2026-10-29 [香港团队内测站](https://yanluai.cn)已上线：关闭注册，管理员开通账号并提供一次性密码设置链接，停用邮件；登录和资料保存可用，小红书关键词采集于11月3日接通并验收，DeepSeek整理的最新结果见项目状态。11月1日按用户确认收敛到main：功能PR只检查，合并main后自动发布；旧内测分支流程首次实际约102秒。服务、持久数据与发布方式见[部署说明](../docs/accounts-and-deployment.md)。旧本机18080 SSH转发属于上海历史入口，不能与香港站或本机开发混用。

## 安装与启动

先在**仓库根目录**安装 Python 依赖：

```bash
uv sync --project backend --extra api --extra model --frozen
```

然后进入 `frontend/`：

```bash
npm ci
npm run api:check
npm run build
```

回到**仓库根目录**，准备本机 `.env`；已有配置保留，没有时参考 `.env.example` 新建。模型服务地址、模型 ID 和密钥只填在服务端 `.env`。

修改 `.env` 后重启网页服务和 worker，让两个进程重新加载配置。

官网公告自动检索目前使用 **DeepSeek官方Search/Fetch**，请在仓库根目录的 `.env` 设置：

```dotenv
MODEL_PROVIDER=api
MODEL_API_BASE=https://api.deepseek.com/v1
MODEL_NAME=deepseek-flash
MODEL_API_KEY=在本地填入你的官方DeepSeek密钥
```

其他兼容OpenAI的模型地址不能替代此模块的官方联网接口。也可单独设置`DEEPSEEK_API_KEY`与`DEEPSEEK_MODEL`用于官网检索。密钥只放服务端配置，前端不填写。Windows现有虚拟环境可执行以下命令检查配置（不联网、不输出密钥），随后去掉`--preflight`运行真实验收：

```powershell
.\backend\.venv\Scripts\python.exe scripts\check_notice_following_local.py --preflight
.\backend\.venv\Scripts\python.exe scripts\check_notice_following_local.py
```

验收创建并清理临时账号、独立数据库及本地18135服务，使用真实HTTP登录、Huey、官网搜索/读取和模型整理，会产生API费用。默认检查华理化工学院、华理材料学院及复旦化学系；可用`--targets <JSON文件>`指定3—7项。首次建立基线；后续增量验收用一条真实官网通知的受控缓存缺口重放，不伪造官网当天发布或内容变更。结果写入忽略的`var/following-live/report.json`；全部学院完成为`passed`，核心链路完成但部分官网失败为`passed_with_source_failures`，不会将后者计为全学院验收通过。失败状态和用量也会记录。浏览器新闻栏仍应结合页面验收核对。

启动网页与 API：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-web serve
```

打开 [本机工作台](http://127.0.0.1:18080)。此进程同时服务 `frontend/dist` 和使用用户身份的 `/web-api/*`。原内部 Bearer API 不挂载在网页服务上；脚本需另启 `baoyan-xhs-api serve --port 18082`，避免端口冲突。未构建网页时首页会明确提示运行 `npm run build`。

本机默认开发配置下先完成注册和邮箱验证。开发模式默认把验证/重置邮件写到 `var/accounts/outbox/*.eml`，不会发送到真实邮箱。用本地邮件文件内的链接确认邮箱后登录；链接只用于本机测试，不分享私有邮件目录。生产邮件配置、域名和服务器准备见[账号与部署指南](../docs/accounts-and-deployment.md)。

另外在仓库根目录的独立终端启动 worker：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-worker
```

真实采集还需要 MCP 和小红书登录：

```bash
python3 scripts/xhs_service.py install
python3 scripts/xhs_service.py start
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs login
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs status
```

`login` 返回二维码文件路径，操作者用小红书 App 确认，以 `status` 返回已登录为准。已安装时无需重复 `install`。只有网页/API，没有 worker，任务会停在排队；只有页面连接成功，也不代表小红书已登录。更多配置见[模块 README](../backend/src/baoyan/modules/xiaohongshu/README.md)。

## 开发模式

保持 Python 网页服务运行，在 `frontend/` 启动：

```bash
npm run dev
```

打开 [Vite 开发页面](http://127.0.0.1:5173)。页面热更新，`/web-api` 代理到 `127.0.0.1:18080`；Python 命令默认允许开发来源 `http://127.0.0.1:5173`。请使用此精确地址，`localhost` 或其他端口不是默认允许的开发来源。需要调整时同时修改 Vite 代理和 Python 的 `--dev-origin`。

开发模式限制本机访问；账号和资源归属在前后端都已接入。生产配置使用固定HTTPS来源、显式密钥和Secure Cookie，由HTTPS反向代理连接后端。当前团队内测为closed/disabled；选择invite注册时需SMTP和邀请码，不能使用开发本地邮件。已购云资源、域名与当前部署进度见[项目状态](../docs/project-state.md)；云端小红书连接仍需独立验证。

不要在 `VITE_*`、前端代码或浏览器存储里放服务端凭据；Vite 环境值可能进入浏览器构建。

## 接口类型与检查

后端 Pydantic 模型和实际路由是唯一来源；生成脚本分别从小红书内部 API 和挂载的账号路由生成两个模块的 `api.generated.ts`。生成脚本使用临时数据目录及假队列，不读取真实任务、不调用模型或小红书，也不创建一份顶层 contracts JSON。

在 `frontend/` 执行：

```bash
npm run api:generate  # 修改后端接口后重新生成 TypeScript
npm run api:check     # 检查生成类型是否过期
npm run typecheck
npm run build
```

Linux/macOS 默认使用 `backend/.venv/bin/python`，Windows 使用 `backend/.venv/Scripts/python.exe`；也可通过 `BAOYAN_PYTHON` 指定已经安装后端依赖的 Python。生成过程显式UTF-8。画像类型同样从实际Pydantic路由生成。后端行为检查在仓库根目录运行：

```bash
uv run --project backend --extra api --extra model --frozen pytest
```

浏览器验收覆盖注册、验证、登录、资料保存/刷新、退出及切换账号、密码重置；同时检查桌面/窄屏、键盘焦点、表单错误、空记录、断线、取消和部分失败。合成状态预览与真实小红书/模型验证分开记录；当前没有自动 Playwright 端到端测试。

## 隔离的界面验收

构建前端后，可以在仓库根运行以下入口，用临时数据库验证页面状态：

```bash
backend/.venv/bin/python backend/tests/web_preview.py
```

打开 `http://127.0.0.1:18081`，用合成邮箱注册；验证邮件目录会在终端打印，打开邮件中的链接验证再登录。临时账号库也与真实工作台隔离。页面始终显示“示例数据”提示，不执行真实小红书或模型请求。查询中包含“部分”“失败”“空结果”“等待”可分别检查对应状态；等待情境可通过页面停止。其他输入返回合成的完成结果，选择总结时可以检查引用、HTML和图片处理。Ctrl+C结束后临时数据自动清理，真实工作台的任务库不受影响。

## 接入下一个功能

1. 在 `src/modules/<功能>/` 增加真实页面、接口调用与必要样式。
2. 以后端实际接口生成类型；模块的业务规则和凭据仍留在后端。
3. 在 `app/App.tsx` 增加路由和导航，在 `app/HomePage.tsx` 增加功能入口。
4. 复用已有按钮样式、弹窗和错误反馈，有实际重复时再提取组件。
5. 验证加载、空结果、失败、成功和窄屏操作，再接入首页。

目前路由、导航和首页入口显式声明；没有通用插件注册框架，也不预建未来功能卡片。新增 SPA 路由时同步后端 `baoyan.web` 的页面路径允许范围，确保直接刷新可用。

视觉实施参考 [Anthropic frontend-design](https://github.com/anthropics/skills/blob/main/skills/frontend-design/SKILL.md)；交互、可访问性和响应式验收参考 [Vercel web-design-guidelines](https://github.com/vercel-labs/agent-skills/blob/main/skills/web-design-guidelines/SKILL.md)。以真实浏览器检查补充类型与代码检查。后续路线见 [roadmap](../docs/roadmap.md)。

## 图文与扫描件

`/reading`支持材料PDF/图片及本人小红书来源的页图选择、后台进度、预览、原始转写、人工核对修订、整理引用与另存材料库。类型由实际reading API生成，模块边界与上线状态见[reading说明](../backend/src/baoyan/modules/reading/README.md)和project-state。


## 悬浮助手不迷鹿

登录后，[`Bumilu.tsx`](src/app/Bumilu.tsx) 用 [H1 像素鹿](../docs/frontend-review/bumilu/h1.webp) 显示悬浮助手。桌面显示 74px，720px 及以下显示 64px。鼠标靠近会抬头、平视或低头，离开时恢复朝向。点击或按 Enter 可轻跳并切换帮助面板。可拖动或用方向键移动，隐藏后从顶栏的爪印按钮唤回。开启系统「减少动态效果」后不再跟随指针、散步或播放逐帧动画。

原稿动图只用于对照。页面按交互播放[像素图](src/assets/brand/bumilu-pixel.png)中的动作，每帧 37 × 37 格，帧序见 [bumilu.css](src/app/bumilu.css)。其他位置的青岚和鹿径字标不变。构建后从仓库根运行 `python frontend/tests/brand_mascot_browser.py`，使用装有 Playwright 和 Chromium 的 Python 环境及模拟接口。

## 温暖工作台与不迷鹿（2026-11-08）

独立前端改版使用Impeccable，设计事实在根PRODUCT.md、DESIGN.md。首页、侧栏和移动菜单共用app/navigation.ts的功能分组。所有入口沿用原路由，首页读现有材料、申请提醒和小红书API，账号变更继续复用AuthBoundary的取消与缓存清理。

app/Bumilu.tsx提供可拖动/键盘移动的悬浮不迷鹿，可隐藏并从顶部唤回。localStorage仅保存同设备的坐标与显示偏好，业务资料仍来自按用户授权的API。每次挂载先建立任务状态基线，随后仅对观察到的活动任务终态变化提示；材料edit成功后触发yanlu:material-saved。宠物提供页面说明和任务入口，主要业务仍由功能页面完成。

插图src/assets/bumilu.png由本轮ImageGen生成，包含原始提示词来源信息，经Vite生成带哈希assets路径。桌面与375px的合成账号验收截图位于忽略var/frontend-qa。实际线上启用以PR和发布记录为准。

### PR36首轮审核修订（2026-11-12）

工作台首页之外，导航统一为我的资料、导师推荐、信息搜集、面试准备、申请与进度五组。首页完整渲染所有分组，快捷入口通过路由匹配navigationItems并使用条目图标；不依赖分组/条目下标。375px顶部保留当前页面标题。验收与后续任务见[PR36审核记录](../docs/frontend-review/pr36/README.md)。
# 导师知识库本地开发入口

新增`/mentor-library`（姓名查档）、`/mentor-library/mentors/{mentor_id}`（详情）和`/mentor-library/matching`（画像匹配比较）。API为`/web-api/mentor-library`，沿用Cookie和公共request封装。后端设置`MENTOR_LIBRARY_DIR`并激活数据版本后才能查询；模型解释另需现有worker。当前仅本地开发，未上线，原导师工具保留。数据导入和验证范围见[模块说明](../backend/src/baoyan/modules/mentor_matching/library/README.md)。

共用导航中的“导师发现与匹配”现进入知识库；模块内“画像匹配比较”进入`/mentor-library/matching`，规则匹配不依赖联网搜索或模型配置。`/mentor-discovery`、`/mentor-matching`分别标注为旧联网工具和两样本工具，保留原URL及历史记录，不与新数据库流程混用。桌面、手机和首页复用此配置；线上入口尚未发布更新。

## 2026-12-05共享底座（本地，未发布）

共享设计令牌、背景、按钮反馈、原生下拉、Menu、Loading、PageHead等组件及稳定品牌占位接口见[底座组件说明](src/shared/README.md)。工作台新增真实入口页脚，顶栏主行60px、内容1280px；收藏夹移至消息速递右侧。业务页面布局、小鹿造型及首页入场动画留待下一批。本地实现不代表已上线。
