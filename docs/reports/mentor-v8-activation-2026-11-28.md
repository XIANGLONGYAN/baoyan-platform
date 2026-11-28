# 香港导师库v8激活记录

日期：2026-11-28，北京时间14:24前后。负责人本轮明确要求处理已上传v8交付。

## 数据与落点

- 私有交付：`/var/lib/yanluai/private-handoff/mentor-v8/mentor-library-v8-20261126-163939.zip`（324,205,275字节，15个条目，解包1,316,212,092字节）。未执行包内脚本。
- 包SHA-256：`5c499a6b3181c312d9a65e8b3567fdf76983ac982137ed92e26f31ef4e5ca69b`，与交付SHA256SUMS.txt一致。
- 版本：`all-review-indexed-20261126-v8`；数据库SHA-256：`02dcf85449192aaab7745ac4c3ad8dd4193244808b27efc5f0d99c96be7036be`，与版本manifest一致。
- 线上根：`/var/lib/yanluai/xhs-app/mentor-library`，current.json原子激活该版本。目录0750、文件0640，yanluai服务身份可读；原私有交付和隔离准备副本保留。
- 40,974条导师档案、68,573条评价索引、1,294条评价来源、18,604条官网目录、1,495条招生证据。数量来自版本元数据与实际检索计数。

## 实测与边界

- SQLite完整性及外键检查通过；4个登记附件逐一校验哈希通过；schema 1与当前线上Library查询代码兼容。
- 服务身份读取40,974条通过；正式HTTPS临时账号登录204，状态、姓名查询、详情、评价接口均200；未登录401。未记录导师、评价或学生正文；合成账号及会话已清理。
- 本次保持交付库原有评价展示标记，未对数据逐行重新审批。API继续按当前代码的authenticated_display规则过滤正文；未将技术完整性核验说成内容质量、来源许可或真实模型推荐质量验收。
- 网站与worker未重启；公网health正常，应用代码revision保持4815102b6bd1b09b0a07060a3a12ec9ef38bc120。未部署尚未合入的导师PR。

## 回退与证据

- 首次激活前无旧知识库指针。备份／激活记录目录：`/var/backups/yanluai/mentor-v8/20261128T062341Z-4eb2ed5d`。原始ZIP及prepared-5c499a6b3181c312副本保留于私有交接目录。
- 运维工具遇到激活后的查询或HTTPS检查失败会恢复原指针；首次激活失败则移除新指针，保留版本排障。该回退行为的首次／已有指针两种情况均在合成测试中通过；本轮实际生产激活成功，未触发回退。
- 本轮8项本地行为测试通过，覆盖压缩包路径穿越、包／数据库篡改和HTTPS失败回退；没有运行或声称完成隔离完整恢复演练。
- [#124：私有包结构诊断](https://github.com/XIANGLONGYAN/baoyan-platform/pull/124)、[#125：校验和激活操作](https://github.com/XIANGLONGYAN/baoyan-platform/pull/125)。均仅运维工具，不触发应用全量构建发布。
- [准备校验46116204534](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46116204534)、[生产激活和HTTPS验证46116348748](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46116348748)均SUCCESS。
