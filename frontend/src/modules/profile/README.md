# 个人资料

`/profile` 使用 B 数据层的 `Basic`、`ResumeRecord` 和统一材料文件库。名片展示姓名、本科背景、研究方向与关键数字；页签为履历、目标、证明材料。

- 履历按十类展示，精选按 `featured_order` 取前四项。卡片详情使用浏览器原生 View Transitions；浮现、翻面和悬停使用 CSS / Web Animations API；减少动态效果时直接呈现最终状态。无新增前端依赖。
- 基本情况入口在名片右侧；本科背景从该入口打开教育履历编辑，避免并存两套事实。百分制成绩标为“均分”，其他计分制沿用 GPA 展示并带分母；论文数只统计明确的论文，新增成果可选择论文、专利等类型。
- `RecordEditor` 保留记录的 `id`、`source_section`、`source_key`、未知 `details` 和未更改的附件；目标沿用 `sections.tsx`，分别保存研究兴趣、升学目标、择校偏好。
- 文件夹统一显示现存文件，支持分类、下载、重命名、删除、拖拽上传和当前简历替换。简历上传继续使用已有的哈希去重机制。
- 获奖证书图片上传后调用识别接口；所有建议初始未勾选，逐条核对修正后，仅确认选中的记录。文件名按用户确认后的时间、名称和等级更新。刷新后可通过“查看识别记录”恢复未确认建议，无需再次调用模型。删除已挂接文件时显示服务端的解绑提示。
- 所有请求使用 `shared/http.ts`；异步链写请求传原始 `expectedUser`，卸载后停止后续写入。资料写入带乐观锁与稳定请求编号，冲突保留草稿，显式放弃后才重新读取。履历、基本情况及目标编辑在取消、Escape、点击遮罩和离页时保留未保存修改的确认。

浏览器验收：`frontend/tests/profile_browser.py`、`profile_identity_browser.py`、`session_switch_browser.py`；1440 / 390px，使用真实合成账号和 SQLite，模型仅为服务端桩。证据在 `var/profile-proof/`、`var/profile-identity-proof/` 和 `var/session-switch-proof/`，CI 上传步骤保留 `if: always()`。
