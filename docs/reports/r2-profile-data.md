# 个人资料第二轮：B 数据层交付（2026-11-27，待审核）

已核对共享 `CONTRACT-A.md`：A 的问卷草稿与保存接口可继续使用本数据层；迁移版本不携带 questionnaire_state，不改变问卷保存日期、不遮住较新草稿。对应旧库专项1项通过。

分支 `feat/r2-profile-data`，基线 `95eece5b5a`。未推送、未开 PR、未合并、未部署。

实现基本情况、十类版本化履历、旧问卷三方合并后的事实转换、启动幂等迁移与下游兼容投影。旧库追加一次迁移版本，不重写历史。文件沿用材料存储，新增分类、重命名、缩略图、照片转正/2000px/JPEG/HEIC、输入压缩后5MiB检查，取消100份限制；证书识别仅保存待确认建议，显式确认才创建履历和文件关联。右上角和资料页只使用姓名，未填时使用登录邮箱前缀，账号 display_name 字段保留。

接口：`PUT /profile-intake/basic`、`PUT/DELETE /profile-intake/records/{id}`；材料文件 PATCH/thumbnail/recognize/recognitions/confirm-recognition。基础身份和 request expectedUser 防串号机制保留。完整跨执行方合约位于负责人共享目录 `/volume/pt-dev/users/yxiang03/code/baoyan-platform/var/design-refs/r2/CONTRACT-B.md`（仓库外）。API 类型从实际路由生成。

决定：每次基本情况/履历变更生成完整资料版本；问卷按变化事实块更新稳定槽位；嵌套成果留在项目 details.outcomes，避免产生双份来源；保留旧问卷未校验的联系人值；已关联文件删除返回 FILE_IN_USE，用户先解除关联；识别默认生成竞赛记录，可在确认时改类别；识别重命名为建议，由调用页确认后单独 PATCH；证件照按方案五分类归 other，由用户从图片中选择。

完整后端回归 **902通过、6跳过、0失败**（472.92秒）；6项为本机环境不支持的既有 information_search_browser 测试。整套收集之后补的问卷迁移优先级测试单独通过，最终资料专项 **18通过**。另资料相关60项、面试/履历33项和模型传输脱敏专项1项复验通过。`uv lock --check`、`npm run api:check`、`typecheck`、`test:home`（17项）、`build`通过。全部10个浏览器脚本已执行，并在修正后取得通过；交付版本最后一轮 **10/10浏览器脚本全部通过**（materials_editor、notice_page、profile、profile_identity、profile_wording、reading_outreach、research_form、session_switch、wechat_invitation、zhihu_follow）。

本地日志 `/volume/pt-dev/users/yxiang03/tmp/r2-B/`：`backend-verified.log`、`portfolio-delivery.log`、`api-check-last.log`、`typecheck-last.log`、`home-last.log`、`build-last.log`、`browsers-delivery.log`。证据截图位于忽略的 `var/*-proof/`（profile、profile-identity、session-switch等），CI已加姓名1440/390验收和always上传步骤。尚无远端CI运行，因为任务明确禁止推送和建PR。新增专项覆盖旧 SQLite、不可变历史、三方合并、Node 实际 acquireProfile、隔离/幂等/并发、敏感值过滤、多段教育、照片转正/HEIC/大原图、证书识别桩和显式确认；浏览器增加 identity 并将 session-switch 扩至1440/390，原安全断言保留。公告浏览器脚本补充等待其自建 worker 完成再清理临时库，避免交互成功后目录被后台线程重新创建。另补查成绩单独保存不生成学校、清空描述不复活旧事实、第二段教育不覆盖本科、重放事实JSON保持稳定。

限制：未使用真实模型，证书质量和真实账号验收由负责人后续完成。新资料页面/文件夹交互属于 C，此处只提供后端。服务端对个人资料字段、文本模型边界、导师 Gateway 脱敏，但证书图片像素未做本地 OCR 脱敏，上传前需遮盖图片内的敏感文字；这项不能报告为已实现自动保护。

环境记录：所有环境、缓存、临时目录、日志均在挂载卷。首次 uv 选择到了 `/opt/venv/bin/python` 作为解释器，发现后立即停止并在本工作树显式用 `/usr/bin/python3.12` 重建环境；未安装或修改 `/opt/venv`。保留修正前后日志于 `/volume/pt-dev/users/yxiang03/tmp/r2-B/uv-sync*.log`。未使用 GPU。
