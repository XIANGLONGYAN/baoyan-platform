# 本地体验文案收敛

日期：2026-12-03。状态：本地提交交总控统一备份，未推送、未提 PR。工作树 C:/Users/13910/.codex/worktrees/message-digest-open-sources/ponyfish。来源对话 01a2356f-169d-7780-a017-d38f775ec1a4（当前环境路径）。

## 已完成

- mentor-outreach/PaperReading.tsx：删除模型摘要后泛化的核对/通读提醒，保留真实 text_truncated 条件提示及全部错误与上传文件对应确认。
- applications/ProgressPanels.tsx：勾选文字缩为“我已核对对象、事实和依据”；required、确认值及提交门槛不变。
- information-search/WorkflowSearch.tsx：两处通用失败提示合并为一处“搜索未完成，请重试”；恢复任务提示和数据不足状态不变。
- xiaohongshu/ResearchPage.tsx：去掉覆盖泛化说明和缺省兜底，标准后端 coverage 仍保留“图片内容未识别。”，其他非标准 coverage 内容继续保留。

## 公告建议补丁（未装配）

没有编辑 NoticesPage.tsx。var/copy-cleanup/notices-detail.patch 仅建议去掉详情底部“如有变更，请同步修改申请记录。”，保留截止日期、版本变化、未提取完整要求、字段警告、权限/读取失败。当前文件未发现更明确的重复免责声明，因此该建议需总控/消息负责人按反馈判定后装配，不算已完成页面改动。装配前检查并重生成上下文，避免覆盖正在编辑的文件。

## 验证

npm run typecheck、npm run build、npm run api:check 通过。已有 search_workflow_browser.py 在1440px/375px通过。记录 var/copy-cleanup/；未增加文字镜像测试。此次未重跑导师论文、申请和小红书详情的专属浏览器流程，需总控联合体验验收；页面文案已静态复核，具体错误与数据不足提示保留。

## 剩余与责任

总控/消息负责人装配公告建议及微信转入提示，联合体验后统一决定是否提交。未碰 #177 工作区/分支；未改其他人已修改的文件。共享体验树已有其他人的修改，勿按全树 diff 认定本轮范围。

## 总控复核补正

删除 ResearchPage.tsx 创建失败区域固定句“如果刚才连接中断，直接重试即可，同一份需求不会重复创建。”，保留 errorMessage(create.error) 具体错因。与前述四个独立文件一起仅作本地提交，不包含 NoticesPage.tsx 或消息负责人文件。

补正验证：重新执行 TypeScript 与生产构建通过；静态检查创建失败区域保留 errorMessage(create.error)，固定泛句已消失。完整独立文件差异及空白检查通过。
