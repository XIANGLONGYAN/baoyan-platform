# 导师匹配

入口 `/mentor-matching`。按当前Cookie账号读取已确认画像版本，Python网关保管原工作流运行凭证；浏览器只获得账号绑定的公开运行ID。原版前端、两位导师证据、LangGraph工作流、图谱比较、咨询和反馈迁入本模块。

后端Python API在 `api.py`，Node私有运行位于 `node/`，仅监听127.0.0.1:18787；内部认证从服务器账号密钥派生，不进入浏览器。Node保留原版checkpoint和FileStore；数据写入MENTOR_DATA_DIR，生产为 `/var/lib/yanluai/mentor`。CI按锁文件构建依赖并随发布打包Linux Node运行时，systemd单独启动。引入此私有进程是为复用已验证的原工作流，后续是否迁入Python应单独评估。

POST `/web-api/mentor-matching/start` 只接受profile_revision，不接收客户端画像；GET `/runs/{id}`及咨询／评分／重试均按当前账号检查运行归属。同一账号同一版本复用运行，不自动重复付费。

当前仅两位真实导师样本，不宣称跨校全网覆盖；研究契合与能力准备参考不等于录取概率、名额或培养体验。

本地真实DeepSeek推荐已完成并得到有据候选。前端类型检查和构建通过；网关新增检查验证账号归属与运行凭证不泄露。云端可用性以发布后实际运行结果为准。
