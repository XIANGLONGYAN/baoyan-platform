# 官网公告浏览器与定时关注验收

验证日期为 2026-11-23，北京时间。

## 正式工作台

[正式健康检查](https://yanluai.cn/health)返回版本 `f74199e19608f1ee25146e37ea649de78e1b27f3`。该版本的[发布任务](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/45155729503)通过，包括上线时的 worker 存活检查与两个临时账号的公告隔离测试。正式版的「关注院校」在登录、回到页面或主动检查时派发。该版 Huey 的五分钟定时入口只派发旧版搜索条件订阅。生产运行日志及 Chromium 部署状态尚未取得实时核验。

## 本地验收

- 真实 Chrome 通过高校官网原链接读到[上海交通大学机械与动力工程学院 2026 年预推免办法](https://me.sjtu.edu.cn/YanJS/mainnotice/7569.html)，返回标题、3,462 字正文及同一出处。天津大学智算学部首页可读取，首页只用于发现链接。
- 用隔离账号、SQLite、真实 Huey 周期入口和受控来源模拟三轮刷新。第一次建立基线，第二次写入一条新通知和一条截止日从 25 日改为 26 日的更新，第三次复查同一版本没有重复提醒。另一账号没有收到消息。排队后账号失效时停止检查。
- 1440px 与 375px 的真实 Chrome 测试用隔离账号点击保存后台每日检查，核对请求、保存回读和布局，公网上游使用合成数据。动态正文测试使用真实 Chrome 渲染合成高校页面。

## 上线后验收

由管理员从部署机确认 `yanluai-worker` 为 active，并在该服务日志中确认 `baoyan.notices.dispatch` 正常执行。使用临时已验证账号勾选每日检查，先运行基线并核对收件箱，再等待定时任务实际轮到该账号，使用受控官方源增量或等真实新增公告，保存原链接、检查时间、通知版本及本人收件箱结果。无需修改真实用户的关注项。

调度沿用 [Huey 的周期任务](https://huey.readthedocs.io/en/latest/guide.html#periodic-tasks)，由现有 worker 每五分钟检查到期配置。FreshRSS 的[自动刷新实现](https://freshrss.github.io/FreshRSS/en/admins/08_FeedUpdates.html)同样分离调度频率和每个订阅的更新间隔。
