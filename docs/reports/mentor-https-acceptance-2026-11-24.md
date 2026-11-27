# PR63独立HTTPS验收记录

验收地址：https://mentor-test.yanluai.cn。固定运行代码e2248987c01306b1bc370626b1023e1f5370dd80，数据delivery-20261120-v2（4,339位）；不是生产yanluai.cn。2026-11-24已执行真实HTTP会话与API链路，私有原始报告保留在本机导师工作树var/mentor-library/https-acceptance-20261124/report.json，不提交账号、凭据、完整画像或请求正文。

## 实际结果

42项检查全部通过，开始/结束时间以私有报告为准，结束为2026-11-24 16:48:06北京时间。

- A/B登录204，认证读取200；导师页、详情直达及匹配页200；知识库状态ready=true、版本正确、总数4,339；列表前两页、姓名查询刘强、M001详情、M007评价索引200。
- 本机交付清单选取有效附件：A普通用户403，B附件管理员200；下载内容SHA-256与交付清单一致。账号公开API未返回is_superuser字段，角色只根据真实授权结果确认，未把null解释为角色值。
- A新解释任务5bcd5421-2310-4555-9adb-67bb7ae1a83b，Web创建202、重复request_id返回同任务、轮询至succeeded，5位候选，explanation_status=succeeded；model_requests=1，prompt2248/completion298/total2546 tokens。没有直接调用worker执行函数；从Web派发后服务后台完成。该证据证明后台新模型链路完成，服务端Huey领取/worker日志仍由维护侧补留。
- B新规则任务dfc8023b-c38e-4a9c-92c4-ae4adf14fba6，succeeded、5位候选、未请求解释；两账号各自比较200。
- 双向读取对方任务404、对方比较404，各自历史200且不包含对方本次任务；退出204后私有历史401。
- 专用测试账号已有画像时沿用，只有无画像时才创建合成确认版本；本轮两条任务与专用账号记录保留供核查，未删除数据库或修改生产数据。

## 交付索引及使用范围

私有交接目录：D:/Projects/baoyan-platform/var/worktrees/mentor-library/var/mentor-library/handoff-pr63-20261124/。包mentor-library-pr63-delivery-20261120-v2.zip和handoff-manifest.json已准备，文件未提交Git。包SHA-256为53da121b8c0a394b8c070f2047ca5b26a36fcdc61e65dc1cc72b095cc97d664f，数据库SHA-256为890562ba5b73de71df91d956fb3926493f29a87279691aced3ae748c5af2be92。

该包仅供本团队独立内测账号查看现有档案、来源及评价索引；本轮无评价正文增量，原工作簿仅授权管理员内部核查。不因交付或哈希核验断言全部第三方来源许可通过，来源与使用范围草稿仍有待确认项。

## 边界与下一步

此轮为真实HTTPS/API验收，不代表浏览器缓存、真实退出切换UI、服务账号OS权限、服务器完整恢复、独立人工内容质量已经验收。服务器部署/权限/备份原始记录由运维补充，不能由客户端成功请求替代全部运维证据。

入口策略：独立站已部署，可以走“数据准备和隔离验收完成后再切正式入口”，不需要为触发审核制造空提交。更新main后的新head必须重新CI，且至少回归真实会话与导航；旧e2248987c结果不自动证明新head整合通过。尚未合并、发布或在PR发送评论。
