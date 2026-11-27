# 收藏夹本地改版交接
2026-11-25。本地基线 5db9b51c8，分支 codex/favorites-local-redesign。
独立副本 D:/ChatGPT/保研agent/outputs/favorites-local-redesign。

## 行为
收藏与笔记页面改名收藏夹，默认打开私人收藏列表。桌面文件夹导航与资料分栏，手机平铺文件夹。复用原有新建目录、链接收藏弹窗、批量移动、标签、私人笔记、取消和恢复收藏。
移出发现经验、推荐和搜索框及文件夹找更多按钮。
旧 scope=history、topic、experienceFolder 搜索链接转到 /research?q=...，可带 folder；普通 q 保留为私人收藏过滤。带 item 或 summary 时保留原收藏/整理详情，优先保证旧资料深链。
导航与经验搜集承接由主控整合，未修改共享导航文件。现有推荐组件和后端保持可供经验搜集复用。

## 验证
npm run api:check、typecheck、build 通过。
Chromium 1440 和 375 页面实操，使用明确合成且有状态的 API fixtures。两种宽度均验证目录切换、新建目录后刷新、移动收藏、保存笔记后刷新、item 深链、旧搜索 URL 跳转、粘贴链接、取消/恢复收藏、无页面横向溢出。
证据 var/acceptance/favorites-1440.png、favorites-375.png、favorites-note-1440.png、favorites-note-375.png。
回归脚本 frontend/tests/favorites-browser.py，先 build，使用安装 Chromium 的 Python Playwright 执行。

## 待整合及审核
共享导航已同步显示收藏夹。
本批不引入经验会话或 scope=private；旧搜索跳转只验证既有统一检索入口URL。
真实账号与数据库持久化、账号切换、外部平台读取本轮未验收。此前公众号收藏失败、小红书连接故障仍待对应修复，本改版不代表故障已恢复。
旧 library-summary-browser.py 仍包含旧文件夹下拉/历史搜索断言，整合时需按新产品流程更新；本轮新脚本覆盖本次变动。
参考 Raindrop Collections 的主题文件夹组织 https://help.raindrop.io/collections。
仅本地提交。

## 2026-11-26 独立主线迁移
分支 codex/library-ui-clean-main，以远端核实的5db9b51c8为基线。只迁移收藏夹前端，不含本地小红书、消息速递、经验会话后端。build含TypeScript、12项单测、API契约检查、Chromium1440/375合成有状态行为通过。普通q保留过滤，历史搜索入口迁往既有经验检索。截图位于本树var/acceptance。未推送、未操作18196。

2026-11-26 01:09，#112 f159ffe0b单次远端检查：open/ready/mergeable，无审核、行内和普通评论。CI45658985871后端及构建通过，旧library-summary-browser等待退役文件夹select失败。已按新私人收藏夹交互适配该脚本，保留summary轮询成功失败、文件夹笔记、六来源过滤、链接保存、延迟创建与草稿、账号隔离及统一搜索收藏重开；两种宽度完整脚本通过。退役的收藏页推荐/历史搜索断言移除，相关后端仍由独立测试覆盖。本补丁无产品代码改动。
