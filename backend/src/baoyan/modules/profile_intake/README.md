# 研究画像采集

2026-11-03：在 `feat/profile-intake` 接入手动问卷、原画像 JSON 导入、当前账号草稿、确认画像版本和历史回读。页面位于 `/application-profile`，沿用工作台账号、React 和 Python API；不启动旧 Node 服务，不使用档案链接中的 Bearer 凭证作为身份。

## 能力与边界

保留原问卷的18类信息：申请进展、升学路径、服务目标、学习背景、外语、经历、技能、研究兴趣、方法、跨专业、职业发展、关注因素、指导需求、地区、策略、硬条件、材料与补充。此次页面先采用选项和原话输入，原版学科树、逐考试表单、逐项目表单、材料上传解析、AI学科识别／方向澄清／画像分析尚未迁移；不能表述为原版所有交互已经等价迁移。

导入只读取 `student_profile`，支持旧画像直接封装和 `data.profile.student_profile`；背景数字字符串及已知字段的未知空值归一化，结构化补充字段保留展示，可在确认前逐题清除。客户端文件上限60KB，服务端请求上限沿用65,536字节。旧凭证、原始答卷、模型画像正文、未确认AI建议／方向对话、历史确认状态不导入。导入先作为当前编辑内容，需用户核对后重新同意保存。不是对旧账号历史版本的批量迁移。

事实、未来目标、偏好、明确限制和未知分开。数据是用户确认的自报，不标记为独立核验。未知方向和暂无经历可以确认，不自动推断为无能力或无合适导师。排名与人数、成绩与计分制成对校验；确认时服务端重新检查必填信息，不信任浏览器的完成声明。

本模块没有模型或搜索调用，不产生推荐任务、邮件或费用。导师匹配将在另一个分支消费明确版本的确认画像；个人资料中的 `target_direction` 不会自动覆盖研究意愿。

## 接口与版本

全部路由挂载在 `baoyan.web`，复用已验证用户的 HttpOnly Cookie 和公共浏览器边界。客户端不能指定 owner；不存在任意账号画像查询接口。

| 接口 | 行为 |
|---|---|
| GET `/web-api/profile-intake` | 本人最新确认画像、草稿及确认版本摘要 |
| POST `/web-api/profile-intake/validate` | 校验 `StudentProfile` 的完成情况，不保存 |
| POST `/web-api/profile-intake/draft` | `student_profile,expected_revision`；保存未确认草稿并递增独立草稿版本 |
| POST `/web-api/profile-intake/confirm` | `student_profile,expected_revision,request_id,confirmed=true,data_processing_consent=true`；重新校验后追加确认版本 |
| GET `/web-api/profile-intake/revisions/{revision}` | 按当前身份读取明确版本；不存在返回404 |

草稿不成为下游确认依据。确认版本不可变；重复的同一请求返回原结果，相同 request_id 改内容返回409。确认时的 `expected_revision` 是最新确认版本，初次为0；草稿的 `expected_revision` 对应独立草稿版本。并发旧版本写入返回409，不覆盖新内容。客户端断网重试同次确认保留 request_id。

结果 `contract_version=profile-intake.v1`，包含 `submission_id/profile_revision/profile_hash/student_profile/evidence/gaps`。同账号确认版本共用 submission_id；hash 是规范化结构化画像的 SHA-256，不是身份或事实真实性证明。证据当前记录到章节级别；导师推荐需进一步定位实际叶子字段。此平台结果封装不同于旧 Node 模块的 `agent-result.v1`，不以同一契约名冒充完全兼容。前端类型由实际路由生成，不手写第二份契约。

## 存储与运行

`ProfileStore` 单独维护 `Settings.data_dir/profile-intake.sqlite3`，复用既有 `XHS_APP_DATA_DIR` 指向的私有持久根目录。当前云端配置对应 `/var/lib/yanluai/xhs-app/profile-intake.sqlite3`；不是将画像写进小红书任务表。采用现有目录可避免新增部署变量，后续若拆分持久根，必须同时迁移备份和配置。

SQLite WAL、短写事务及乐观版本检查；每次操作关闭连接。初始数据库 `user_version=1`，未知数据库或未知版本拒绝自动覆盖。schema变化需显式迁移。现有发布脚本递归备份持久目录中的 `.sqlite3`，因此新库处于现有备份范围；云端新增表及备份恢复仍须合并发布后实际验收，未在本次本地测试中宣称完成。无需修改账号数据库schema。

Windows 使用目录继承ACL，POSIX mode不是Windows ACL隔离证明。Linux执行原权限设置；本机API类型生成修正为选择 `Scripts/python.exe` 并显式UTF-8，避免中文默认值乱码。

## 验证与预览

仓库根运行：

```bash
uv run --project backend --extra api --extra model --frozen pytest -q
```

前端运行 `npm run api:generate` 后，执行 `api:check`、`typecheck`、`build`。新增15项行为测试复用现有真实Cookie与SQLite测试方式，覆盖草稿、确认要求、非法输入、两用户隔离、幂等、并发和历史不可变。

构建后可运行 `backend/tests/profile_intake_preview.py`，在18083端口创建临时数据库和两个明确合成的已验证账号：`profile-preview@example.com`、`profile-second@example.com`；测试密码为 `synthetic-account-password`。仅供本机界面验收，不读取 `.env`，不调用模型、小红书或发送真实邮件，退出进程后临时数据删除。正式使用仍走正常账号流程。

2026-11-03 本地已验证：WSL Ubuntu24.04全量279项通过；Windows新增15项通过；前端API一致性、类型及构建通过。浏览器使用真实本地API与合成账号完成18类填写、保存刷新、v1/v2修订、旧版本不变、JSON导入保持未确认、两用户切换、退出清理及1440/360px布局检查，未执行付费调用。浏览器辅助脚本和截图在忽略的 `var/profile-intake-qa/`，不是学生真实样本。

线上当前尚未合并／发布本功能。Linux完整检查不等于真实学生试点效果；原问卷智能能力与导师匹配继续分阶段接入。

## 待协作讨论

- 公共个人资料与研究画像都保存院校、专业等信息。本轮仅允许显式预填，历史画像保持快照；后续应约定哪份是当前资料的编辑入口、修改如何提示同步，避免静默覆盖确认版本。账号的target_direction不能直接当用户确认研究目标。
- 当前持久根配置仍名为XHS_APP_DATA_DIR，新画像库放在同一目录，运维配置无需改动但命名已偏向单一业务。后续若共同抽取工作台持久根，应统一设计配置兼容、数据迁移和备份；本次不为命名整齐扩大改造。
- 生产和CI是Linux，Windows不具备POSIX权限与fcntl。建议将Linux／WSL作为后端完整验收环境；Windows只保留必要的网页联调能力，不通过删除权限断言来宣称跨平台支持。
