# PR174生产发布与取码恢复（2026-12-02）

## 代码与应用验证

按负责人要求合入#174，固定head `4f62a91ca858abdf5353a9b5980975faf07bcdb9`，merge SHA `b1def47c80a86cf4f8d8c3928cad9d25204fce13`。主应用CI46808551531、采集器CI46808551536均SUCCESS，维护侧另跑10项artifact/会话诊断测试全部通过。

[main发布46820642661](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46820642661)完整检查SUCCESS，安装及公网精确revision通过，但发布后的真实导师模型返回不完整，资料smoke失败导致整个工作流FAILURE，后续业务检查未执行。网站实际已切至b1def47，未伪称原工作流整体成功。

[独立线上补验46826472338](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46826472338)attempt2完成：对固定b1def47版本只重试一次资料真实模型冒烟，其余八项既有合成账号业务检查均继续运行。check_profile_intake、materials、mentor_discovery、interview、applications、notices、reading、mentor_outreach、resume_review共9项全部exit0。第一次attempt因Workbench连接重置，在执行应用脚本前失败；没有为该连接错误重复模型调用。原发布FAILURE保留，补验结果单独记录。

main采集器构建46820642652SUCCESS。生产使用#174已审核artifact15569919229（run46808551536，名称xhs-collector-e6723442b7f394b426222d29075a8aa7a16139b5），管理员下载后二次校验二进制与receipt，不按名称猜测head：

- upstream commit：`3b352aa075d63cd5ebae546c9fe7d7d9b81fa7c9`
- Go：1.27.4
- source SHA：`d59790cb01f0b0c0b94a9670564446cf39e4685220bfe067575b819962c1cf51`
- binary SHA：`3be403ee91fe891336948bb544a41dd6b393b079d8f3f33aabc367491b592c39`

## 香港采集器已安装并实际取码

[安装46826048513](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46826048513)SUCCESS，活动采集任务0，按已审核prepare-xhs --binary校验和原子替换，个人与共享采集器重启，四项服务is-active通过，实际服务UID的浏览器登录探针通过。

旧binary SHA `8be6657a00c1b279fdc28dca8c3c12e7d4edb9ab1490fbe82e5ac6dbef5bf159`备份在`/var/backups/yanluai/collector-qr/20261202T063750Z/collector.before`，收据包含原/新SHA及应用revision。新binary实际SHA与上述受审值一致；未修改或删除真实owner目录及Cookie。原排队安装46820909452在GitHub Set up job阶段空转后取消，未执行服务器安装；该取消不能代指后续成功重试。

[独立取码46826327598](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46826327598)SUCCESS，使用既有保留deployment-health-check身份，9469ms得到非空PNG（客户端已验证PNG响应），qr_payload_exported=false。没有读真实用户Cookie、导出二维码或扫码；租约结束由服务既有保留身份逻辑清理采集器。

[阶段复查46826467802](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46826467802)的request_id `cc49d49330f06d63`：

| elapsed_ms | phase | outcome |
| --- | --- | --- |
| 1 | collector_ready | started |
| 82 | mcp_connect | started |
| 154 | qr_fetch | started |
| 9466 | qr_encode | started |
| 9467 | response | succeeded |

对比修复前25秒和直接MCP60秒均超时，生产新binary已验证取码恢复。个人服务PID357496、北京时间2026-12-02 14:37:58启动，web/worker均正常运行。真实用户需在工作台获取自己的二维码并授权；首次扫码、Cookie保存复用、原任务继续、真实搜索/点点、撤销授权仍需分项验收。管理员已请负责人/同事完成本人扫码并反馈时间，不能把独立取码成功称为真人扫码或点点完整验收。Issue157保持开放至这些验收完成。

安装器维护补修#178已另行复核并合入，专用CI46826289584、维护侧6项回归通过；修复部分restart/prepare失败后旧binary恢复时两服务必须重新加载的边界。此次成功安装未触发回滚，无需为补修重复安装/重启。

## Issue158最新交接状态

已回读开发侧新说明，当前为“授权凭据已在Windows私有JSON准备好，等待私密文件交接”，不是继续断言负责人无凭据。管理员Linux不能读取同事的Windows绝对路径，已建立`/volume/pt-dev/users/yxiang03/private-handoff/issue158/`（0700）接收位置，约定文件zhihu-search.json为0600；同事也可沿自己已有香港授权将文件置于`/etc/yanluai/zhihu-search.json`（0600）。不要将凭据放聊天、Issue、Git或CI工件。

阶段复查46826467802时生产配置、web/worker的ZHIHU_ACCESS_SECRET仍false，服务器一次性安装文件不存在；本机接收文件也尚未到位。已在Issue158回复具体私密接收位置并向负责人询问交接，尚未安装或调用额度/业务检索，不新建key或充值。文件到位后可继续既有固定安装与服务重启/加载验收。网页登录入口精简不等于服务器API配置完成。
