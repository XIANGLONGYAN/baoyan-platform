# 小红书地域跳转与登录检查修复

## 2026-12-20 · #233 发布探针候选修复

[管理员现场记录](https://github.com/XIANGLONGYAN/baoyan-platform/issues/233)显示香港从 `/explore` 跳转海外，新采集器改走 `/login` 后安装探针仍失败，站点保持在 `664b40d439`。现场只留下通用工具错误。以下是可以复现的原因及处理办法。具体触发项仍待香港受控安装确认，[#232 的同一上下文诊断](https://github.com/XIANGLONGYAN/baoyan-platform/pull/232)可作为补充证据。

12 月 19 日三次安装步骤分别用时 [52 秒](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/50483446732)、[54 秒](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/50486784634)和 [55 秒](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/50488473271)。这包含上传和回滚，最近一次未触及当时安装器的 90 秒进程上限。总时长无法区分浏览器导航、资源等待和页面识别失败。

### 已验证的差异

| 条件 | 原实现 | 候选行为 |
|---|---|---|
| 海外页有资源未结束 | 等满 20 秒，未访问登录页 | 识别海外域后在原页面回到国内，最多一次 |
| 登录页上无关图片未完成 | 即使有可见登录标志也等满 20 秒 | 页面可以交互后核对登录标志，不等所有资源完成 |
| 选择器两端在不同的开放组件内 | 对每个组件分别执行完整选择器，漏掉跨层关系 | 从最内层元素逐级核对祖先和可见性，不读取封闭组件 |
| 页面脚本稍后跳转 | 可能错过区域跳转，或把其他站点的相似元素当成已登录 | 每次在同一份文档内核对协议、主机、端口和标志，要求信号稳定 300 毫秒 |
| 两个标志冲突、图片不可见、只有验证页或跳转循环 | 失败阶段丢失，冲突可能误判 | 未取得明确状态仍然拒绝，扫码后状态保留 500 毫秒稳定检查 |
| 占位图先显示，另一个元素才有可用图片 | 可能取到客户端无法展示的占位值 | 仅在用户主动取码时检查图片编码与 PNG 文件头，跳过不兼容的占位值 |
| 页面退出时要求确认 | 状态已确定仍可能卡在关闭页面 | 状态检查结束后直接关闭本次检查独占的临时浏览器 |

页面导航和状态识别仍共用 20 秒预算，浏览器、登录身份和会话保持不变。检查只返回是否看见有效标志，取码接口才返回图片。未新增平台重试、跨账号复用或跳过验证。部署仍使用 `deployment-health-check` 独立测试身份，调用一次 `check_login_status`，仅明确的已登录或未登录通过。

### 管理员操作顺序

1. 按[工程手册](../engineering.md)核对 PR 最新提交和基线的全部必需检查、构建及安装器测试。由负责人 Rebase and merge，记录新主线完整 SHA。下列操作始终以该 SHA 为准，主线变化时重新核对。
2. 主线自动发布和安装操作共用并发组。建议安排一个维护窗口，先更新采集器再发布应用。若自动发布仅在前期构建且 `Publish team trial` 尚未开始，管理员可暂停这次发布安排，保留独立的 `Build reviewed XHS collector` 和安装器检查，安装后重新运行完整的 `Check and publish`。已进入上传或激活时不要中途取消，待状态明确后再操作。
3. 从合入后的主线构建获取对应的 `xhs-collector-<SHA>` 产物 ID。确认产物、收据、安装器及清单摘要一致。本候选 Linux amd64 SHA256 为 `c6b90f7fc984a069f1c4fcc1d66c9937989f213a29edc3db3cee848845478d47`。在无活动采集任务、无进行中扫码的维护窗口，通过主线 `Hong Kong service diagnostics` 的 `install-reviewed-qr174` 安装一次。不要上传自编文件，不改真实用户会话。
4. 安装器用当前应用的 Python 和服务账号检查真实租约。旧版本会丢失阶段信息，兼容逻辑仅在一次性子进程中观察原 SDK 返回，不改变检查结果。失败自动恢复，核对原程序摘要和四个单元各自的状态。回滚失败或服务器不稳定时立即停止，交管理员排查。不要连跑探针。
5. 安装成功后，若应用仍在旧版，从同一主线完整运行发布。若已有成功激活记录，先核实在服版本再判断是否只需业务补验。检查主线六组必需作业、版本包、激活结果、公网健康检查的完整 SHA 以及业务验收。安装成功、应用上线、个人扫码和搜索分别记录。

### 如何看失败阶段

| 固定阶段 | 下一步 |
|---|---|
| `probe_busy`、`probe_connection_failed`、`probe_transport_failed` | 查空闲容量、个人服务、套接字和启动状态 |
| `login_browser_start_failed`、`login_page_open_failed` | 查服务账号的浏览器缓存、依赖、资源和沙箱权限 |
| `login_initial_navigation_failed`、`login_domestic_navigation_failed` | 分别检查首个入口和国内入口是否可达 |
| `login_dom_inspection_failed` | 核对浏览器进程是否仍在、当前页面能否执行检查 |
| `login_regional_redirect_repeated`、`login_unexpected_origin` | 对照同一上下文的跳转顺序。确认已登录和未登录行为后再评估直达国内入口 |
| 以 `_document_timeout` 或 `_dom_timeout` 结尾 | 分别指文档迟迟不可交互、文档可交互后没有明确标志。阶段前缀区分初始页与国内回退页 |
| `login_qr_hidden`、`login_qr_source_missing`、`login_signals_conflict`、`login_signal_unstable` | 核对可见性、图片就绪、冲突或短暂标志 |
| `probe_upstream_error`、`probe_inconclusive`、`probe_process_failed` | 旧采集器或未知格式未能给出细分原因。先核实二进制和运行版本，勿导出原始响应 |

安装器只接收预留退出码。正常发布只接受完全匹配的固定阶段，客户端对普通用户的错误格式不变。交接只记录阶段、产物 ID、摘要、是否回滚及服务状态。

### 本地证据

- 基线 `02cb8d4a8c`。按仓库锁定 Go 和上游源码在 Windows 交叉编译、Linux 原生编译，分别重现原版和候选摘要。两端运行隔离 Chromium 页面测试。Linux 下 13 个时序场景各复跑 5 次，模拟扫码保存后换浏览器检查复跑 3 次。
- 在独立测试副本中只把状态检查的目标地址换成本机两个站点。串起临时浏览器、采集进程、个人会话服务和 Python 探针，20 个用例均符合预期。配旧版应用时，海外页慢资源、国内页慢资源、跨开放组件三种场景，原版分别用 22.21、22.13、22.24 秒后失败，候选分别用 2.69、2.59、2.43 秒通过。重复跳转、验证页和状态冲突仍被拒绝。每例只租用一次并释放。此处时间包含本机进程启动，测试副本不用于安装。
- 与 `664b40d439` 及候选 Python 分别用本地套接字与 MCP SDK 核对 8 个合成结果。每轮仅租用、检查、释放一次。用 Linux 实际采集器进程、隔离测试浏览器和本机拒绝网络的测试服务验证启动失败和首次导航失败可区分。该测试浏览器不代表香港实例的实际版本。
- 本机临时浏览器真实匿名检查各一次。原版 10.27 秒，候选导航逻辑 5.67 秒，均返回未登录。原版在第 1.76 秒到达海外站，第 5.67 秒才完成加载。网络和页面会变化，两个样本不足以推算平均提速。未读取真实用户状态，未操作香港服务器。
- 历史参考见 [12 月 2 日安装回执](pr180-postscan-production-20261202.md)。[12 月 4 日发布失败](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/47327228128)至[下一次成功发布](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/47474846558)期间，采集器、小红书模块和部署脚本都没有调整。此前恢复无法证明本次故障的唯一原因。

## 2026-12-02 历史修复与安装记录

当前追加：登录检查兼容补丁，基线main fb1ae448d645cf5a56aeebf9564b0baadc407aa9，最新产物及边界见文末“登录状态检查补证”。下方原取码批次收据为历史证据。

核查：2026-12-02。基线main 54381eaf68ab1baee954e79162123d8bc6cab48f；独立工作树xhs-qr-navigation，未修改微信来源线程代码。

## 改动与证据

上游固定3b352aa的FetchQrcodeImage无条件进入/explore并MustElement等待固定QR；管理员已证实同UID匿名落地rednote.com时该DOM不存在，/ai_chat可回国内页。补丁仅实际检测rednote落地后回退国内入口，复用同一owner浏览器、不清Cookie、不改session生命周期。去除本函数Must panic，20秒总预算内检查实际登录DOM或非空QR src，失败返回固定无URL阶段信息。无延长25秒服务期限。

Windows Go1.27.4 SDK来自go.dev，官方SHA256 178ab98950ac69ab25069307dc6ade79f3816e414cce95b4da166a115cde1e7e；LinuxCI SDK官方SHA256 7226736c2339719cda28fbf3a54d71aa63bcefe376e98cef00034268dab24840。源归档和产物收据如下（未含QR/会话）：

```json
{
  "upstream_commit": "3b352aa075d63cd5ebae546c9fe7d7d9b81fa7c9",
  "go": "go1.27.4",
  "source_sha256": "d59790cb01f0b0c0b94a9670564446cf39e4685220bfe067575b819962c1cf51",
  "binary_sha256": "3be403ee91fe891336948bb544a41dd6b393b079d8f3f33aabc367491b592c39",
  "platform": "linux-amd64"
}
```

两次Windows交叉Linux编译摘要一致。真实Chrome+本地HTTP fixture五场景通过：区域重定向→国内延迟QR、原国内QR、已登录、无QR、回退仍无QR。真实匿名Chrome仅一次公开FetchQrcodeImage，7.856秒取得非空QR，logged=false；未保存QR、Cookie或导入用户会话。原始integration导航panic断言已同步为Error，profile清理断言保留；Windows编译该integration成功，实际Linux运行由新增CI承担，尚未本地声称通过。

主控整合树相关Python测试9 passed、2 skipped（Windows不支持项）；脚本编译通过。CI浏览器发现步骤显式检查非空/可执行；构建脚本显式空或不存在的--browser在构建前报错，两个反例通过（artifact专项4 passed）。未传该参数仍允许只构建。Python覆盖坏artifact不替换原程序→缺artifact不回旧版→合法artifact成功→重复安装不下载；覆盖完整补丁幂等与漂移拒绝。独立采集器CI对固定源执行实际ChromiumDOM、Linux原integration、构建及受审manifest SHA核对，上传binary+receipt；原deploy.yml同时接入前端登录失败恢复专项。

## 管理员安装和回滚

合入并等待`Build reviewed XHS collector`绿，取同commit的`xhs-collector-<SHA>` artifact。上传到服务UID可读的临时目录。先备份原程序（不含用户数据）：

```sh
sudo install -m 600 /var/lib/yanluai/xhs-mcp/bin/xiaohongshu-mcp-linux-amd64 /root/xhs-collector-before-qr
sudo sha256sum /root/xhs-collector-before-qr
sudo python3 /srv/yanluai/current/scripts/deploy.py prepare-xhs --binary /absolute/path/xiaohongshu-mcp-linux-amd64
sudo systemctl restart yanluai-xhs-sessions yanluai-xhs-mcp
```

安装在目标bin同目录创建临时文件，写入后先对固定SHA校验，chmod0700，再Path.replace原子替换。校验失败不会替换旧程序；重复调用维持已匹配版本。系统服务实际加载与扫码仍由管理员在零活动任务时安排，不删除owner目录。现有prepare不会自动重启已active的个人服务，因此上述明确restart不可省略。

回滚：管理员先按现有发布流程回到原应用revision（避免新manifest误认旧binary），并恢复已记录SHA的原程序：

```sh
sudo cp /root/xhs-collector-before-qr /var/lib/yanluai/xhs-mcp/bin/collector.rollback
sudo chown yanluai:yanluai /var/lib/yanluai/xhs-mcp/bin/collector.rollback
sudo chmod 700 /var/lib/yanluai/xhs-mcp/bin/collector.rollback
sudo mv -T /var/lib/yanluai/xhs-mcp/bin/collector.rollback /var/lib/yanluai/xhs-mcp/bin/xiaohongshu-mcp-linux-amd64
sudo systemctl restart yanluai-xhs-sessions yanluai-xhs-mcp
```

## 待实际验收

本轮未操作服务器。CI尚待主控提交后执行；香港服务UID/内置Chrome取码、本人扫码完成、扫码后真实搜索仍需管理员部署后探针及用户验证。本地匿名成功不能等同香港修复上线；Mac官方包未加入地域补丁。


## PR175安装失败回滚补证

只读审核main eccf8280发现：多unit restart部分成功后失败或超时时，原restarted标志尚未置位，磁盘虽恢复旧binary，已启动的服务仍可能加载新binary。prepare-xhs本身也可能enable --now启动共享采集器后health失败。最小修复在任何安装异常恢复旧binary后无条件重启两个采集服务；回滚本身失败明确报固定rollback failed，并保留原安装异常cause，不输出子进程原始输出。不改变artifact、owner授权或会话目录。

离线WSL对照：原安装器在部分重启失败、部分重启超时、prepare换包启服务后失败、回滚重启失败四条新测试均失败；修复后含既有artifact校验的6条stdlib unittest全部通过。所有服务命令、系统路径、UID操作均mock/重定向到临时目录，未操作服务器或真实会话。原测试的外机固定临时目录改标准TemporaryDirectory，新增路径限定三分钟CI，未修改完整应用deploy workflow。管理员原安装job状态与是否已执行需主控另外核对，本地测试不代表已部署。


## 登录状态检查补证

用户反馈“手机已确认、工作台仍未登录”后，只读定位到已复现缺口：原CheckLoginStatus新建浏览器加载本owner Cookie，仍直接/explore并只看channel；QR取码已经回退国内入口，状态检查未做同样处理。本轮把QR与CheckLoginStatus统一到同一实际地域导航和DOM判断：仅实际落到rednote才/ai_chat回退；最终落地必须为国内入口域名；可见channel明确为已登录、可见非空QR明确为未登录，空白/未知页面或二次跳出国内域名返回固定不含URL的检查错误。仍以真实网页状态为准，没有使用手机提示直接置为已登录。

取码仍20秒上限，API检查继承原请求期限；未改后台WaitForLogin的4分钟独立context、Cookie保存、owner隔离、已保存会话。受控DOM复现已证明取码ctx取消不影响原page的后台检测和Cookie读取。本轮没有请求真实二维码、读取/复制用户Cookie、修改服务器或重启服务；用户现场是否Cookie成功保存仍待Issue157管理员脱敏回执。

固定Go1.27.4及源归档摘要不变；patch脚本增加CheckLoginStatus替换、原始snapshot SHA校验，原文件和已完成的本补丁可幂等重复应用，漂移拒绝。更换补丁后使用新的构建输出目录，从锁定源归档开始，避免复用旧overlay目录。独立collector CI已显式执行全部三个Go回归入口：QR5个、public CheckLoginStatus12个（国内/地域已登录与未登录、空页、回退仍rednote、未知host、祖先display:none/visibility:hidden隐藏QR、隐藏channel伴随可见QR及单独隐藏channel）、取消QRctx后后台成功1个，共18场景；本地真实Chrome+拦截/本地HTTP通过，未请求平台。Python相关10 passed、2 Windows skips。原Linuxintegration保留在CI执行，本地Windows只编译过，不声称运行完成。

最终三次Windows交叉Linux编译摘要一致；当前manifest固定新摘要，收据为：

```json
{
  "upstream_commit": "3b352aa075d63cd5ebae546c9fe7d7d9b81fa7c9",
  "go": "go1.27.4",
  "source_sha256": "d59790cb01f0b0c0b94a9670564446cf39e4685220bfe067575b819962c1cf51",
  "binary_sha256": "cc294d99039d510696b71d6f34d88c860ec9abf6df541d175893b546c2e07375",
  "platform": "linux-amd64",
  "patched_login_sha256": "afb5fe1f1a64303ce28d5eb4876703a82968bebac0c7dbb70b87816d18297d07",
  "navigation_sha256": "cf80b124310b0c4af45c326a01cc2ec2750857c63e3a8de24154f416e246e462"
}
```

CI的artifact上传前必须与该manifest SHA匹配。安装仍沿前述prepare-xhs --binary原子校验及备份/回滚机制，不增加全机Go或网络配置。本轮同时更新install-reviewed-qr174操作：必须显式填写本仓库的正整数collector_artifact_id，安装器固定EXPECTED与本收据相同；runner和服务器共同校验二进制、receipt的upstream/platform及当前release manifest，保留idle/备份/回滚。其他诊断操作不要求该输入；不接受任意URL或用户指定期待SHA。

管理员接续顺序：本PR正式CI通过、合入并实际发布含新manifest的应用版本后，在Hong Kong service diagnostics选择install-reviewed-qr174，填主控交付的本轮实际CI artifact ID。ID在构建成功后才产生，不在代码中填占位值。安装完成后先确认该owner现有登录态能否识别，再决定是否需要本人重新扫码；不预先清理或重置既有会话。现场部署和本人登录结果仍不属于本地验收结论。

主控组合树验收：相关pytest 9 passed/2 Windows skips，安装器WSL标准库8项全部通过；包含选定ZIP成功→require_artifact组合校验、摘要/receipt不匹配与重复成员拒绝、旧安装失败恢复用例。未调用外部平台或操作服务器。


可见性审查补修：判别元素必须有非零布局矩形，元素及祖先不得display:none、visibility:hidden/collapse或opacity:0。仅隐藏QR或仅隐藏channel时保持未知错误；隐藏channel不覆盖可见QR的未登录判断，WaitForLogin不变。新增四条真实Chrome DOM对照在原776352实现全部失败，修复后18场景全过；artifact专项4 passed，幂等/漂移与可重复构建继续通过。最新binary/navigation摘要已在上文收据与manifest同步，旧9819产物不再可安装为本候选。
