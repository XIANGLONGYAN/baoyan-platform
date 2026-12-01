# 知乎平台连接入口与本机阅读器检测

本批基于 main e0706882ae，平台连接新增知乎官方登录入口、收藏夹入口和本机阅读器绑定检测。复用生产扩展 `yanlu-local-reader-v2` 的 `ping`/`ready`/`unpaired` 协议，未创建新的后端接口。绑定完成事件自动重查，手动可重查；关闭弹窗和切换账号会结束旧检测。检测只证明阅读器绑定当前工作台账号，不证明知乎登录。

登录与续读步骤在折叠说明中。知乎登录由本人在官方页面完成；收藏正文遇门槛后的显式继续由独立 #97 提供，本 PR 不实现或替换该阅读核心。

验证：npm run build（含 TypeScript）、npm run typecheck、npm run api:check。平台连接受控浏览器运行完整页面，验证 1440/375 像素、官方登录与收藏路由及下载链接、阅读器无响应/未绑定/已连接、绑定事件与切号状态清理，同时保留既有小红书扫码和微信关注管理回归。截图为受控账号和受控响应，不含生产私人数据。

- [桌面截图](platform-1440.png)
- [窄屏截图](platform-375.png)

本轮未进行真实本人知乎扫码、生产额度或真实原文续读验收；当前工作树无私有配置。生产配置及额度应由主控沿已授权环境单独核验，不能从“配置存在”推断可用。

本地命令（Windows，复用现有 Edge 独立受控浏览器上下文）：

```powershell
$env:BAOYAN_CHROMIUM_EXECUTABLE='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
uv run --project backend --extra api --extra model --frozen python frontend/tests/platform_connections_browser.py
```

日志与临时截图位于忽略目录 var/zhihu-connection、var/platform-connections。主控整合后须审最终组合差异，不把此处局部证据当成 #97 或公众号候选的最终验收。
