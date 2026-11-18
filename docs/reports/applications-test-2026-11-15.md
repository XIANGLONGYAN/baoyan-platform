# 申请管理模块测试记录 · 2026-11-15

测试代码基线：main `e543af3fbd84daae815b625862db76ee9ca2a5b2`。本轮只测试和记录结果，未修改业务代码、测试源文件或生成类型，未发布。

## 结果

申请业务流程在本次范围内可用。后端专项8项中7项通过、1项失败；3项跨模块联动全部通过；Edge无头浏览器10组操作全部通过，未捕获JavaScript页面异常。前端TypeScript及生产构建通过。两项原始检查存在Windows兼容问题，详见下文，不能将本轮描述为所有检查全绿。

环境：Windows、Python 3.12.14、Node 24.21.0，Python与前端依赖按现有锁文件安装。页面使用真实本地FastAPI、SQLite与生产构建，服务器仅监听127.0.0.1:18131；两个合成账号及材料、申请均保存在临时目录。未使用线上账号或生产数据库，无模型调用、邮件发送或外部采集。结束后浏览器及本地服务器已关闭，页面验收临时数据库已自动清理。

## 已执行范围

| 检查 | 结果与证据 |
| --- | --- |
| `test_applications.py`全部8项 | 7通过、1失败；创建/编辑、请求回放、过期修订冲突、历史、归档恢复、固定材料/画像版本、无效输入、提醒、Offer、搜索分页、重新打开数据库及用户隔离均执行。失败项的提醒断言全部已通过，末尾POSIX文件权限断言在Windows失败 |
| 公告转申请 | `test_gateway_records_watches_sources_versions_and_application_import_are_owned`通过；覆盖确认导入、来源、请求回放、公告更新冲突与跨账号访问 |
| 导师草稿转申请 | `test_generated_material_and_draft_contact_are_version_pinned_and_replayable`、`test_sources_jobs_generation_and_application_handoff_are_owner_isolated`通过；模型与搜索使用合成输入，不代表再次验证真实模型效果 |
| 前端静态检查 | `npm run typecheck`、`npm run build`通过 |
| 原始接口类型检查 | `npm run api:check`退出码1，12个生成文件全部报不一致；诊断确认12个文件均仅CRLF/LF不同，统一换行后与实际后端生成内容完全一致；没有改写原文件 |
| 浏览器操作 | 下列10组全部通过；无JavaScript页面异常；1280px桌面与375px手机视口 |

浏览器10组：

1. 合成账号登录，初始申请列表为空。
2. 新建学校、方向和备注，未保存草稿刷新恢复。
3. 创建项目，关联材料v1、填写截止时间和联系记录；保存后刷新数据一致。
4. 站内提醒设为知晓、显示已知晓并恢复提醒。
5. 原材料更新v2后申请仍固定v1；主动改用最新版再保存，引用变为v2。提交阶段只保留面试提醒。
6. 将v1载入编辑器后另存v3，原v2仍保持原来的已提交状态。
7. 填写Offer，归档后活动列表消失，再恢复归档，项目累计保留6版历史。
8. 新建第二份Offer，勾选两项目并实际打开对比表，两校及培养类型可见。
9. 375px编辑页和Offer对比页无整页横向溢出；对比表使用局部横向滚动。
10. 搜索学校过滤列表；退出后以第二合成账号登录，申请列表为空，读取第一账号项目返回404。

## 发现的问题

### 1. 文件权限测试只适用于POSIX

位置：`backend/tests/test_applications.py:96`。断言要求SQLite文件的`st_mode & 0o777`严格等于`0o600`。Windows上的`chmod`和权限位不能表达相同的POSIX访问权限，实测得到`0o666`，使该测试失败。

这次失败没有发生在提醒业务断言中。该断言应按平台区分；Windows实际访问控制需要另验ACL，不能因业务测试通过而声称Windows文件权限也已验证。当前未修改实现或跳过原断言。

### 2. 接口类型检查未处理CRLF

位置：`frontend/scripts/generate-api.mjs`末尾`--check`分支，直接用读取的文本和生成文本作严格比较。本工作副本12个生成文件使用CRLF，生成器输出LF，因此原始检查全部报过期。

独立诊断对12个模块逐一从实际后端重新生成并在内存中统一换行，内容全部一致。后续可让检查统一换行，或明确生成文件的Git换行规则。本轮保留原文件，未以重新生成掩盖原因。

## 原始证据与边界

原始证据位于忽略目录`var/applications-qa-20261115/`：

- `pytest.xml`：原始8项专项结果，保留权限断言失败。
- `integration.xml`：3项联动测试结果。
- `api-diagnostic.json`、`api-diagnostic.mjs`：12个模块的原始/换行规范化比较与诊断脚本。
- `browser-results.json`、`browser.mjs`、`run_browser.py`：最终10组页面操作结果和可复用的本地验收脚本。
- `desktop-compare.png`、`mobile-compare.png`、`mobile-editor.png`、`second-account.png`：合成数据截图。
- `failure.png`、`failure-page.txt`：调试阶段严格标签定位器超时的现场；已改用现有表单的name定位后完成最终验收，不是业务保存失败。

未重跑整仓后端回归，未验证当前线上部署、生产并发、全部字段/浏览器组合、Windows ACL或真实模型质量。结论仅对应当前本地代码与上述测试范围。
