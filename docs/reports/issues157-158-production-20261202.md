# 2026-12-02：PR161上线与Issue157/158运维结果

## PR161已发布并加载

负责人明确要求合入并处理两项Issue。#161固定head `56bbd2992467cb8b707978f7ab28abad934e9da1`的完整CI46748516939成功；维护侧复核三个变更文件，另运行6项日志行为测试通过。合并提交为`2bdd90b7079930f9c78ab532fcc4a0c1c45f06cd`。

[发布46796710887](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46796710887)整体SUCCESS：1552项后端通过、1项跳过，前端/API/构建/浏览器检查、安装、精确公网revision及发布后业务检查成功。公网health独立核对为上述SHA。激活重启期间一次502后恢复；没有将切版前旧版本报告为新版本。此前Office转换失败已由主线#167改为保留报告、不阻断无关发布，本轮未将Office转换宣称成功。

普通发布不会重启既有个人供应进程。[重启46798929980](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46798929980)在发布互斥队列后执行，共享服务器发布锁；确认当前源码含诊断类、活动采集任务0后，仅重启`yanluai-xhs-sessions`。运行成功，新PID353225，启用时间北京时间2026-12-02 11:15:37，服务active。没有重复enable、修改用户Cookie或替用户扫码。

[重启后路由复查46801458829](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46801458829)成功：个人服务运行且开机自启、socket及私有配置存在；web/worker均运行并加载相同预期socket，权限和inspected字段全部true。

## Issue157：上游取码阶段已定位，实际取码尚未修复

[重启后独立取码46801306709](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46801306709)使用供应服务既有保留身份`deployment-health-check`，不涉及真实用户账号；不输出图片/令牌/上游错误原文。短租约关闭后由现有供应逻辑停止并释放该探针采集器。结果约25130ms返回ConnectorError，没有二维码。

[事件复查46801455315](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46801455315)返回关联ID `3b48311986afada2` 的可信阶段记录：

| 累计耗时ms | phase | outcome | error_type |
| --- | --- | --- | --- |
| 0 | acquire | started | — |
| 2 | collector_ready | started | — |
| 85 | qr_lock | started | — |
| 85 | mcp_connect | started | — |
| 139 | qr_fetch | started | — |
| 25109 | qr_fetch | failed | TimeoutError |

可以确认采集器已就绪、MCP连接成功，失败在上游二维码调用等待阶段；不是socket未启用、权限不足或MCP建连失败。#161诊断能力已实际加载，但诊断上线不等于取码修复。

[直接MCP限时对照46801713462](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46801713462)仍只使用上述保留探针身份，避开供应QR路径25秒上限、总调用等待60秒，结果60060ms TimeoutError且无二维码。没有改变生产时限或无限重试。不能仅靠延长25秒时限宣称修复。

### 公开页面与锁定采集器入口对照

[中文匿名浏览器对照46798494702](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46798494702)以实际服务UID、采集器缓存Chrome二进制和zh-CN语言创建全新上下文：

| 请求 | HTTP | 最终页面 | 锁定二维码选择器计数 |
| --- | --- | --- | --- |
| `https://www.xiaohongshu.com/explore` | 200 | `https://www.rednote.com/` | 0，正常点击可见登录后仍0 |
| `https://www.xiaohongshu.com/ai_chat` | 200 | `https://www.xiaohongshu.com/explore` | 1 |

先前英文默认探针46798161636观察到相同跳转差异；中文对照用于排除默认语言差异。探针没有加载个人浏览器状态、输出正文/截图/二维码，也没有绕过平台安全验证。真实采集器的其他启动选项未由这个Playwright探针完全复制，不能把跨进程对照说成同一实例内部重定向已被直接观测。

锁定上游commit `3b352aa075d63cd5ebae546c9fe7d7d9b81fa7c9` 的`xiaohongshu/login.go:FetchQrcodeImage`先导航`/explore`，再等待`.login-container .qrcode-img`。上述对照与qr_fetch超时相符，提示地域跳转/入口兼容问题；需要开发侧按实际锁定采集器修正并验证登录导航。没有修改锁定二进制或凭空更换来源，也没有把/ai_chat返回QR元素称为点点已接入或可用。

当前main仍未包含点点适配器和跨适配器的每owner会话契约。开发侧需提供适配器分支/准确origin/运行依赖，保留平台验证与用户授权，不向前端传Cookie。独立撤销授权接口、真人扫码后自动继续原任务、关闭/重启/升级后的真实授权复用、点点问题/回答与来源链接仍待各自验收。当前不要求用户反复扫码；先修好可用二维码路径，再安排本人真实联合复测。Issue157保持开放。

## Issue158：缺凭据，按负责人决定保持未配置

[生产检查46797019005](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46797019005)与发布后复查46801455315均确认：

- `/etc/yanluai/workbench.env`无非空`ZHIHU_ACCESS_SECRET`；
- 实际web/worker进程均成功检查，加载字段false，服务正常运行；
- 约定一次性文件`/etc/yanluai/zhihu-search.json`不存在。

仅检查上述项目生产范围与选定字段，没有扫描系统凭据库、输出秘密或完整环境。负责人明确回复“目前没有，先保持未配置”。因此没有安装凭据、创建key、充值或调用额度/搜索；Issue已回复，保持等待授权凭据的状态。网页个人登录与阅读器连接不能替代服务器公开检索API凭据。

## 工具与验证范围

本轮运维工具由#168—#172提供，只接受固定操作：白名单日志事件、选定字段布尔、零活动任务后的诊断重启、独立匿名/QR探针及合成Office故障对照。日志白名单两项回归通过，源码/工作流差异和语法已检查。诊断脚本从main传入既有OIDC/Workbench通道，未新增公网SSH、共享云账号或打印密钥。证据与进度保存在挂载卷`tmp/issues157-158-20261202/`；未将私人会话加入Git。

旁路Office对照46797022577使用合成文件，Word可输出PDF，但PPT转换在default/gen/svp三种模式均exit134。它与个人会话取码是不同故障；本轮未进一步更改Office包、用户文件或全局环境。
