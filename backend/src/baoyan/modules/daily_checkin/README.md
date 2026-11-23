# 每日打卡

首页卡片使用 `GET /web-api/daily-checkin/today` 查询，点击后通过 `POST /web-api/daily-checkin` 打卡；路由在 `baoyan.web.create_web_app` 注册，身份沿用登录依赖。前端公共请求封装会添加 `/web-api` 前缀，模块只传 `/daily-checkin`，避免路径重复导致 404。无单独打卡页面。

以北京时间自然日计算，每账号每天一次，无重抽与补签。七档运势权重为 10/20/20/25/15/7/3，四十个活动中选择两宜两忌，类别不重复并过滤跨类别主题冲突。娱乐文案与申请事实无关，不调用模型。

数据写入应用私有数据目录的 `daily-checkin.sqlite3`；账号与日期联合主键，事务串行化首次抽取，完整 JSON 快照包含文案、词库版本与打卡时间。查询不产生打卡记录。连续天数在未打卡时可承接昨日，漏一天后归零，下次打卡从一开始。

拒绝数据库或直接父目录为符号链接，创建数据库时设置私有文件权限。Linux校验0600；Windows仍需依靠服务账号ACL，不能以POSIX模式位代替权限验收。

前端沿用私有请求取消与账号缓存清理，查询键包含账号；每分钟、回到窗口及服务端下次零点刷新状态。揭晓支持减少动画偏好，失败可重试。同日重试始终读取原卡片。

验证：`backend/.venv/Scripts/python.exe -m pytest backend/tests/test_daily_checkin.py -q`；前端运行 `npm run api:check`、`npm run typecheck`、`npm run build`。实际浏览器交互与线上发布需分别验收，不能以离线测试代替。
