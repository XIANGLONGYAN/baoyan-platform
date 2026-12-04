# PR188生产发布与采集器安装（2026-12-04）

## 审核与合入

负责人明确要求审核PR188，合入发布后按Issue157安装对应产物。固定head `77f8a41f427621d3e4c8bf3c86643ea8b3c99e07`，base `4645d35fc546c9e781519ec2829568151a91c728`，三套正式CI成功，PR发布按规则跳过。完整15文件差异维护复核无阻断，维护侧扫码事件、会话诊断、补丁产物及安装回滚28项通过，另6个subtests通过。初轮命令错误使用旧工作树模块，已改绝对PYTHONPATH、确认模块来源后复验通过；不将环境误引当作产品缺陷。

已合入merge SHA `a6c5f363fb83d8cbcbae46402222c534617a851f`。实际tree `c9161c459f80cc647c3458718f43f5d28d4a2dfc`与PR正式测试merge一致。

自动审核曾对同一提交超时两次，触发既有尝试上限；这不是CI失败、模型额度用尽或已经发现阻断。此次由维护直接复核，没有重新消耗一轮自动模型审核。

## 产物校验

使用正式collector CI47104362436的artifact **15717233701**，名称`xhs-collector-0a1f8527bd9ad7222badfdefb3c82fdfa674d27e`。已重新下载并逐项验证：

- ZIP SHA256：`3880b29a5f1d3075888b1b75c1f37653c532d4ae68e6d55b80dc218107820962`
- binary SHA256：`1063b41b73a4da38413b8005e7ae7ddf31ce97d33bfbc8b5fbfbf382ec2a0d1a`
- upstream commit：`3b352aa075d63cd5ebae546c9fe7d7d9b81fa7c9`
- Go：1.27.4，platform：linux-amd64
- patched login SHA256：`922459ec60696e8522e19a0fb871aa68d9d7bdd286ef456d53062619a71ec9a2`
- navigation SHA256：`f1fdef2bdd0b1b740bfe9a6bb46627460afbc88554933a964cf8bb4fe00d3bd7`

receipt与manifest、installer固定摘要一致；service.go及四个scan overlay文件摘要也逐项与受审源码核验，非仅引用构建日志。

## 安装前现状

[同owner检查47256466468](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/47256466468)在2026-12-04T03:05:35Z确认：账号唯一匹配，旧binary为cc294d99…，Cookie普通文件100字节、mtime仍2026-12-01T13:35:34.936910Z，confirmed-login不存在。该次状态检查返回ConnectorOrOtherError，不能改写为明确未登录。最新任务为2026-12-03T12:51:00Z的LOGIN_REQUIRED失败，未读取任务正文或Cookie内容。

## 发布、安装与验收

- [应用发布47256438571](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/47256438571)
- [采集器安装47256543420](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/47256543420)，显式artifact ID15717233701，排在发布并发组之后。

[应用发布47256438571](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/47256438571)整体SUCCESS：后端1658项通过，前端/API及所有既有浏览器回归通过；应用安装、公网精确revision和九项线上业务检查全部成功。公网health独立核对为`a6c5f363fb83d8cbcbae46402222c534617a851f`。

[安装47256543420](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/47256543420)整体SUCCESS，原始允许字段回执：

```json
{
  "installed": true,
  "binary_sha256": "1063b41b73a4da38413b8005e7ae7ddf31ce97d33bfbc8b5fbfbf382ec2a0d1a",
  "previous_sha256": "cc294d99039d510696b71d6f34d88c860ec9abf6df541d175893b546c2e07375",
  "backup": "/var/backups/yanluai/collector-qr/20261204T034014Z",
  "application_revision": "a6c5f363fb83d8cbcbae46402222c534617a851f",
  "active_tasks": 0,
  "services_restarted": true,
  "browser_probe": "passed",
  "real_user_session_modified": false,
  "qr_validated": false
}
```

备份程序为上述目录内`collector.before`，安装在活动任务0时完成，两个采集服务已重载，四项服务active、实际服务UID浏览器登录探针通过。没有触发回滚；没有删除或改写本人Cookie，qr_validated=false仅表示安装未签发新二维码。

## 同账号与诊断加载复核

[单账号检查47261156147](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/47261156147)运行成功，确认实际binary为上述新摘要，Cookie仍100字节、mtime不变。该次实际登录检查仍返回error/ConnectorOrOtherError，**不能报告本人已登录，也不能将错误改写为明确未登录**。新实例PID391828、北京时间11:42:54启动，随机instance_id `824a6b29cb42def815e250c647bb0f5a`。

新诊断已实际生成并通过严格schema/同owner单实例校验：2026-12-04T03:43:15.381802348Z，stage=checked、code=error。scan_id为32个0，表示本轮是扫码前状态检查，不是扫码等待、识别或保存成功。这个结果证实新Python/Go诊断已加载，同时保留真人登录检查未通过的事实。诊断动作运行成功不等于业务登录成功。

[路由47261328159](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/47261328159)SUCCESS：个人供应运行且自启、socket存在；web/worker运行、加载同一预期socket并有访问权限，所有选定元数据检查通过。

本轮尚未进行真人重新扫码、真实搜索或原任务恢复，也没有证据把当前检查error归因为唯一的现场根因。后续由开发总控依据该事件继续核对检查错误，准备必要的一次同账号联合验收，不要求反复重扫。

## 后续操作边界

PR188包含等待/识别/保存/超时/替换终态及短期owner HMAC、实例和扫码编号关联；新诊断不能追溯以前没有记录的扫码过程。新增运维PR191（CI47257273721成功）使既有单账号诊断读取该owner唯一活跃实例的随机编号及运行时严格校验后的扫码事件，不触发应用发布或服务重启。14项账号/路由检查通过。

保留本人现有会话，优先检查已保存状态，不在安装前要求取新二维码。服务端安装及探针不等于真人登录、实际搜索或原暂停任务恢复通过；Issue157保持开放，安装后再按实际需要统一安排一次本人确认。
