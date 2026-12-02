# 小红书地域跳转与登录检查修复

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
