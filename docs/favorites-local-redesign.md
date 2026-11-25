# 收藏夹本地改版交接
2026-11-25。本地基线 5db9b51c8，分支 codex/favorites-local-redesign。
独立副本 D:/ChatGPT/保研agent/outputs/favorites-local-redesign。

## 行为
收藏与笔记页面改名收藏夹，默认打开私人收藏列表。桌面文件夹导航与资料分栏，手机平铺文件夹。复用原有新建目录、链接收藏弹窗、批量移动、标签、私人笔记、取消和恢复收藏。
移出发现经验、推荐和搜索框及文件夹找更多按钮。
旧 q、scope=history、topic、experienceFolder 搜索链接转到 /research?q=...&scope=private，可带 folder。带 item 或 summary 时保留原收藏/整理详情，优先保证旧资料深链。
导航与经验搜集承接由主控整合，未修改共享导航文件。现有推荐组件和后端保持可供经验搜集复用。

## 验证
npm run api:check、typecheck、build 通过。
Chromium 1440 和 375 页面实操，使用明确合成且有状态的 API fixtures。两种宽度均验证目录切换、新建目录后刷新、移动收藏、保存笔记后刷新、item 深链、旧搜索 URL 跳转、粘贴链接、取消/恢复收藏、无页面横向溢出。
证据 var/acceptance/favorites-1440.png、favorites-375.png、favorites-note-1440.png、favorites-note-375.png。
回归脚本 frontend/tests/favorites-browser.py，先 build，使用安装 Chromium 的 Python Playwright 执行。

## 待整合及审核
共享导航仍显示原名称，主控统一改为收藏夹。
经验搜集需验证接收 scope=private 和 folder 的最终流程，本地这里只验证跳转 URL。
真实账号与数据库持久化、账号切换、外部平台读取本轮未验收。此前公众号收藏失败、小红书连接故障仍待对应修复，本改版不代表故障已恢复。
旧 library-summary-browser.py 仍包含旧文件夹下拉/历史搜索断言，整合时需按新产品流程更新；本轮新脚本覆盖本次变动。
参考 Raindrop Collections 的主题文件夹组织 https://help.raindrop.io/collections。
仅本地提交。
