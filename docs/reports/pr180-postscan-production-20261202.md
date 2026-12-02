# PR180扫码后登录检查生产交付（2026-12-02）

## 审核与合入

按负责人明确指示处理Issue157。PR180固定head `cef987c11974644b268a454f011c46ab762703ed`，完整10文件差异复核，无阻断问题。四套正式CI均SUCCESS，维护侧另跑安装器标准库8项测试通过，包括摘要/receipt拒绝及部分重启失败后的回滚。未重复运行完整本地回归。

已手动合入，merge SHA `d730757f62fd33a12c2a1d17ec0e187fbb20b67d`。合入tree `1d7cf1c0ec0d1a329510350dc8b8797605d1c31e`与正式PR测试merge一致。

- [主线检查与发布46883470162](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46883470162)
- [安装前只读检查46883470471](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46883470471)
- [受审采集器安装46883973475](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46883973475)

## 受审产物

使用PR正式collector CI46836909523的artifact15582796856，名称`xhs-collector-88c43bbc4cfb3d6bed7516cab71aeccd517421c3`。维护侧下载后重新校验ZIP、二进制、receipt和新manifest，组合校验通过：

- ZIP SHA256：`8073173f7d40f7c3becd4c71c717f795fa8f2dffd7b00c60253de597d83b2b97`
- binary SHA256：`cc294d99039d510696b71d6f34d88c860ec9abf6df541d175893b546c2e07375`
- upstream commit：`3b352aa075d63cd5ebae546c9fe7d7d9b81fa7c9`
- source SHA256：`d59790cb01f0b0c0b94a9670564446cf39e4685220bfe067575b819962c1cf51`
- patched login SHA256：`afb5fe1f1a64303ce28d5eb4876703a82968bebac0c7dbb70b87816d18297d07`
- navigation SHA256：`cf80b124310b0c4af45c326a01cc2ec2750857c63e3a8de24154f416e246e462`

安装入口为`install-reviewed-qr174`，显式输入`collector_artifact_id=15582796856`。新应用manifest发布后才允许安装，使用既有部署并发锁、空闲检查、旧程序备份和失败回滚。

## 安装前现状及验收边界

2026-12-02T12:40:56Z只读回执：公网revision仍为`b1def47c80a86cf4f8d8c3928cad9d25204fce13`，web、worker、个人会话服务运行正常；个人服务PID357496，启动时间2026-12-02 14:37:58（服务器CST）。最近30分钟的允许字段诊断事件为空，这既不能证明用户未扫码，也不能证明Cookie未保存。

开发侧此前记录有人手机扫码成功但工作台仍显示未登录；负责人本轮没有确认刚刚执行过扫码。两者不可混为同一次操作。当前未取得唯一合法工作台owner，因此未扫描用户会话目录、读取任何Cookie或声称完成该用户登录态核验。具体账号信息只影响该次会话排查，不是服务端发布前置条件。本轮不要求负责人重新取码或扫码。

子collector stdout/stderr定向DEVNULL，上游Cookie保存日志可能不进入journal。未出现该日志不能作为未持久化的证据。修复覆盖已复现的地域导航误判；真人授权持久化、原任务恢复、实际搜索、隔离及撤销仍需分项验收，Issue157保持开放。

## 发布与安装回执

[主线发布46883470162](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46883470162)整体SUCCESS：后端1556通过、1跳过，前端/API/桌面与窄屏浏览器及视频等既有检查通过；应用上传、安装、公网精确revision与全部九项线上业务检查成功。公网health已独立核验revision为`d730757f62fd33a12c2a1d17ec0e187fbb20b67d`。此前PR174发布中的真实模型失败是历史批次；本轮发布通过，不能沿用旧失败结论。

[安装46883973475](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46883973475)整体SUCCESS，服务器原始JSON回执如下（仅允许字段）：

```json
{
  "installed": true,
  "binary_sha256": "cc294d99039d510696b71d6f34d88c860ec9abf6df541d175893b546c2e07375",
  "previous_sha256": "3be403ee91fe891336948bb544a41dd6b393b079d8f3f33aabc367491b592c39",
  "backup": "/var/backups/yanluai/collector-qr/20261202T131354Z",
  "application_revision": "d730757f62fd33a12c2a1d17ec0e187fbb20b67d",
  "active_tasks": 0,
  "services_restarted": true,
  "browser_probe": "passed",
  "real_user_session_modified": false,
  "qr_validated": false
}
```

安装在活动任务0时完成，实际新binary与受审值完全一致。旧程序已备份在上述目录的`collector.before`；安装器未触发回滚。个人与共享服务均已重启，web/worker/两采集服务is-active通过。探针以实际服务UID和保留测试身份运行真实浏览器登录检查，确认可返回明确登录状态；没有发起新的扫码取码请求或读真实用户Cookie。`qr_validated=false`表示本轮安装未取新二维码，不是取码失败。

[安装后只读路由复查46889438572](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46889438572)SUCCESS：个人服务运行且自启，socket存在；web/worker均运行、加载同一非空预期socket且都有访问权限。全部选定元数据检查通过，未读取或导出会话内容。

本轮已完成服务端部署和探针，不声称验证了此前扫码者的已保存登录或真实搜索。优先由该操作者在原账号刷新登录状态；只有需要追查该次现场会话时，再私下提供工作台账号与时间定位，不能预先清Cookie或要求反复扫码。
