# 个人小红书会话运维

PR188部署及对应采集器安装后，`inspect-157-owner`额外返回该owner唯一在运行采集实例的随机instance_id及经过运行时代码严格校验的当前扫码诊断事件。不读Cookie内容、不打印进程完整环境；只从已核对cwd/可执行文件的目标进程筛取随机实例编号。只有单实例且事件instance_id一致才称为owner关联；缺文件/格式错误/实例不唯一均标记未能核验。该动作仍仅检查状态，不取新二维码或恢复任务。

针对12月3日13:48本人反馈，账号诊断另回读固定北京时间13:30—14:00的个人服务阶段事件，仅输出时间、固定阶段/结果/错误类别和关联号，过滤原始MESSAGE及额外字段。历史事件没有owner字段，因此明确标记为服务整体事件，不能仅按时间宣称属于该账号；扫码等待/保存及前端轮询仍按实际可观察范围报告。

Issue157获负责人私下确认账号后，可用`inspect-157-owner`检查当前固定目标。程序仅查询账号ID与邮箱列，按私下确认邮箱的规范化SHA256精确唯一匹配；源码及输出均不含明文邮箱，禁止继续使用姓氏猜测；零匹配/多匹配只输出数量并停止，不扫描Cookie目录。唯一匹配后仅对该owner读取Cookie和confirmed-login的存在/大小/mtime元数据、对应采集进程PID/启动时间及最多12条任务状态/时间/允许错误码，再通过状态专用租约做一次有界登录检查。输出不含邮箱、用户ID、会话路径、Cookie、令牌、任务问题或正文；未知历史阶段明确为未知。不取二维码、不清会话、不续跑或发起搜索、不重启服务；状态专用租约在需要时可能由既有供应服务启动该owner采集进程。本入口不等于真人扫码、搜索或任务恢复验收。

在 GitHub Actions 的 **Hong Kong service diagnostics** 中选择 main 并手动运行：

- `diagnose-xhs-sessions`：只读检查个人供应服务、socket 元数据及权限、Web/worker 实际进程加载的 `XHS_SESSION_SOCKET`。只输出布尔值；环境不可读时有独立的 `*_environment_inspected=false`，不能当作已经证明未配置。不会启动采集器、签发二维码、发起任务、重启服务或修改应用配置。
- `enable-xhs-sessions`：管理员明确选择后，调用生产当前版本既有的 `scripts/deploy.py enable-xhs-sessions`。该动作复用部署互斥、服务 UID 实际采集器探测、配置写入、Web/worker 受控重启和首次失败回滚；本 PR 不复制服务供应逻辑。该手动动作成功后再执行上述布尔诊断。**诊断及普通 CI 不会自动启用或重启生产。**

两个入口沿用既有香港实例校验、main-only 限制与 OIDC/Workbench 授权。诊断程序临时上传到既有 incoming 目录后执行，不读取令牌、Cookie或应用环境配置文件，不打印完整进程环境；仅筛取运行进程的非敏感 socket 设置。

测试位于`tools/diagnostics/tests`，由独立的 **Check personal-session operations** 在PR或手动触发时运行；只有contents只读权限，不申请香港身份、不发布。运维PR净差异不触及产品发布工作流的main推送路径，因此合入这份PR本身不会触发整站部署和重启。

`web_worker_same_nonempty_socket=true` 只说明两进程加载了同一非空设置；还应核对 `*_expected_socket_loaded`、`personal_running`、`socket_present` 和 `*_socket_permission`。各检查的 `*_inspected=false` 表示未能核验，不能把相应 false 当作已证实未启用或权限不足。这些是服务/路由元数据检查，**不证明本人已登录、上游页面可用或实际搜索成功**，也不会读取本人任务和文章正文。

本次本地测试使用合成 systemd/proc 元数据覆盖一致、缺失、不同路径、权限不足及无运维权限的情况。生产启用未在本次 PR 中执行。合入后可先运行只读诊断，再由管理员决定是否执行显式启用。
