# 申请工作台

入口`/applications`，聚合本人填写的申请项目、进度、材料清单、时间提醒、手工联系记录和Offer并列比较。不调用模型、发送邮件或代办网申；已有账号登录后即可使用，不要求先完成问卷。

## 实现与复用

- `schemas.py`定义实际Pydantic接口；`api.py`通过现有Cookie身份注入读取账号；前端`frontend/src/modules/applications`使用同一OpenAPI生成类型、TanStack Query、私有HTTP与认证缓存清理。
- `store.py`沿用已有材料/画像模块的SQLite事务、乐观修订和幂等写入方式，保存到既有私有目录`applications.sqlite3`。不新增服务、worker或外部存储。
- 业务需求对应功能台账F32/F34及F19手工记录部分，参考来源沿用C03/C08/C11的已核实公开功能；本批没有复制未获许可的外部产品代码或界面。

## 保存与恢复

创建接受request_id及data，更新增加expected_revision。同一编号及内容返回当次已保存版本；编号换内容或过期版本返回409，不覆盖编辑。每次保存形成不可变历史，归档可以恢复，历史版本可以载入编辑器，核对后保存为新版本。没有永久删除入口。

勾选材料表示本人确认准备状态。关联材料按当前账号校验，未指定版本时固定到本次保存的版本；后来修改原材料不改变旧引用。可以明确选择“保存时改用最新版本”。原材料被删除后，历史仍保留当时的标题/版本；继续更新时可先解除失效关联。画像版本及hash只用于关联确认档案，不自动修改用户画像。

网页未保存编辑暂存于当前标签页sessionStorage，并带账号/项目编号和基准版本；刷新可恢复。退出、切换账号由既有认证层清理，不把旧用户草稿带给新用户。服务器更新时保留旧草稿与修订号，冲突需要本人先备份并重新核对。关闭标签页不保证保留未提交内容，正式记录应点击保存。

## 时间、提醒与Offer

所有输入明确按北京时间解释；API必须收到带时区的日期，拒绝无时区值。使用标准库ZoneInfo和浏览器Intl转换；Windows API依赖中包含[Python官方建议的tzdata](https://docs.python.org/3/library/zoneinfo.html#data-sources)，本轮实际执行环境是macOS与Linux，不宣称已完成Windows整体验收。

申请截止仅在了解/准备材料阶段提醒；面试在提交/面试/候补阶段提醒；Offer仅在待决定且有确认期限时提醒；另有本人设置的联系跟进时间。归档、放弃、未录取项目不提醒。以北京时间区分今天/即将到来，以实际时刻区分逾期；网页每分钟更新一次，也会在保存后刷新。

知晓状态可恢复，提醒编号由项目、事项类型和规范化截止时刻生成；改备注不会重新提醒，改日期会生成新事项。提醒显示在工作台内，不发邮件、短信或系统推送。日期与来源本批由本人填写，尚未自动读取学校公告或核实招生政策，不把它当官方公告雷达已完成。

联系记录支持准备联系、已联系、收到回复和补充说明，时间未知可留空；状态只是个人手工记录，没有邮件读取或发送。Offer记录包括培养类型、导师、地区、资助/费用说明、接收条件、确认期限与个人取舍，2～6份按相同字段并列展示。未知不补造，不计算录取概率，不替用户确认接受Offer。

## API与边界

前缀`/web-api/applications`：

- `GET/POST /projects`；列表支持scope=active/archived/all、query、offset、limit（最多100）。
- `GET/PATCH /projects/{id}`；`GET /projects/{id}/versions?before=N`（每次50版）；`GET /projects/{id}/versions/{revision}`。
- `GET /reminders?horizon_days=14&include_dismissed=false`；`POST /reminders/{id}/dismiss`及`/restore`。
- `GET /compare?ids=UUID&ids=UUID`，全部项目必须属于当前账号且有Offer记录。

每账号最多1000个项目，单次网页写入256KiB；每项目材料40项、联系记录80条。所有业务资源、版本、对比、提醒和关联材料按账号校验；浏览器不接触数据库凭据。网页查询参数依据实际OpenAPI声明校验，拒绝未知参数与重复标量，允许声明的数组参数，不另维护一份接口参数清单。这同时修复了旧材料导出revision参数被网页边界误拒绝的问题，并补了真实HTTP状态和正文断言。

验证：`uv run --project backend --extra api --extra model --frozen pytest backend/tests/test_applications.py`；`scripts/check_applications.py`在已部署服务器用两个合成账号测试HTTPS创建/更新/回放、6版历史、材料快照、时区/提醒、归档恢复、Offer比较与隔离，精确清理本轮合成记录，模型调用为0。线上状态以docs/project-state.md为准。
