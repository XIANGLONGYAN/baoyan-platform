# 信息库与消息网页验收

2026-11-18开始，11月19日本地验收收尾。基线main `291bf3e71afdba2c99ce9bfb97c104b5bffec88c`，工作树`yanlu-information-library`，分支`feat/private-information-library`。本轮新增功能未合并、未部署；已有线上版与原业务数据未改。

## 交付范围

- IS04/IS13：原小红书任务详情增加本次正文筛选、已读筛选、收藏/取消；私人标签、笔记、取消后恢复、URL筛选与刷新恢复。
- IS11/IS12：小红书按笔记ID保留首次收藏的正文，公告按明确版本收藏；不改源任务、公告历史、已读状态或原材料。新收藏由Cookie用户从已有来源解析，不接受客户端正文或owner。
- IS14：跨历史任务与当前公告的标题/完整已存正文关键词检索；收藏可查标签和笔记。文字包含检索，多词均命中，不是向量语义检索。
- IS15/IS19：选择固定快照SHA后，一次既有模型整理；段落有来源ID与逐字引文，输入与请求回执持久化，重复请求不重新调用。结果可显式保存独立TXT材料并回跳材料库。
- IN04/IN07：PR40微信文本/文章导入与订阅网页、私人收件箱、分页和持久已读；同时复用PR41院校feed与平台通知，提供统一时间列表。QQ群授权撤销后隐藏历史，Cookie身份不改进程环境。
- IN10部分：提供模块内消息页及复用现有首页/顶栏数据；未重做首页、侧栏或统一通知推送。

## 数据与公共接入

| 内容 | 兼容方式 |
| --- | --- |
| 信息库 | 新增`XHS_APP_DATA_DIR/information-library.sqlite3`：information_items、information_summaries；旧任务/通知/材料库只读或经既有材料方法写入独立文件 |
| 微信QQ | 默认`XHS_APP_DATA_DIR/message-sources.sqlite3`；配置BAOYAN_MESSAGE_DB可与原独立MCP/QQ回调共享。原subscriptions/alerts保留，增量增加alert_reads |
| 用户身份 | 网页来自现有服务端Cookie；独立宿主需用工作台UUID配置BAOYAN_MESSAGE_USER与QQ_GROUPS键；不自动把旧别名数据分配给其他人 |
| 路由 | App.tsx增加`/research/library`和`/research/messages`；旧链接保留；没有修改全局侧栏、首页或全局CSS |
| 服务装配 | web.py新增两个router与私有库初始化；仅微信文本导入允许256KiB，以匹配原50k Unicode字符界限；原端点限制不扩大 |
| 接口 | `/web-api/information-library`与`/web-api/information-messages`，通过实际OpenAPI生成两个新前端类型文件 |
| 发布依赖 | scripts/deploy.py打包加已有message-sources extra，保持与CI一致；不增加新版本、不启动QQ回调或新采集器 |
| 共享基础 | jobs.py、公共http、模型传输、账号实现及现有数据迁移均未改；不重做PR38评论流程 |

## 验证证据与实际边界

后端专项覆盖源隔离、并发/请求重放、版本冲突、取消恢复、旧任务检索、公告指定版本、原快照不变、引用拒绝、整理中断、导出重复/删除、Cookie消息身份、长中文输入、授权撤销、分页与已读。完整后端、前端API/类型/构建、首页Node及原导师Node结果见PR检查与交接，本报告不把旧CI计数当本轮复跑。

独立headless Chrome使用临时本地库和两个合成账号，完成10组页面检查，见[browser-report.json](browser-report.json)。真实操作包括结果筛选/收藏、标签笔记保存与刷新、取消恢复、所选来源→合成模型→材料、历史正文检索、公告版本收藏、消息订阅/转入/已读刷新、1440px桌面/375px及第二账号隔离。页面无JavaScript异常，375px没有整页横向溢出。平台全体通知按原语义对第二账号可见；其私人收藏与微信QQ提醒为空。

桌面流程与手机/第二账号检查分两个独立browser context执行。开始时验收helper把TestClient和Uvicorn复用同一app，出现登录停滞；已改为独立子进程预置数据、全新app提供HTTP服务，未改认证业务。其他首轮失败包括标签/textarea/原生select的精确可访问名称，以及已读请求尚未完成就刷新；已补明确ARIA名称并等待实际保存结果。保存笔记后版本切换残留草稿/反馈的问题已修复，复验通过。

另在已有香港Workbench/DeepSeek配置下执行了一份**单次真实模型样本**，见[model-sample.json](model-sample.json)：合成官方通知与个人经验两个固定来源，1模型/1016成功返回Token。人工复核保留2027入学、2026发布与2025经历的区别，没有补造截止年份/时分，引用存在检查通过。该样本直接验证本分支整理函数与已有模型传输；浏览器中的模型为合成替身，不声称真实HTTP/Huey/HTTPS模型全链路或广泛效果评测。

服务器没有新建账号或业务任务，没有改线上current、配置或真实数据。单次模型进程已终态，临时源码和压缩包清理，私有report/model.out/model.err保留。不重跑该付费样本。未做本轮真实小红书采集、真实公众号或QQ沙箱联调，也未发送消息、邮件或提交申请。

## 剩余项

- QQ真实联调仍缺测试应用/获准群/HTTPS回调进程的本轮核验。现有QQ服务接口保持，网页仅展示配置状态，不能据此证明回调正常。
- 微信目前是主动转入与文章链接读取，不是公众号自动监测或微信群全量监听；未匹配输入只有预览，不自动长期归档。
- 信息库未自动替换旧收藏正文；小红书新版本比较、HTML/PDF跨URL归并、向量检索、图片修订联合整理、资料多轮问答后续分别验收。
- 未新增小红书定时大规模采集或外部推送。统一列表是各现有来源的最近窗口；公告与平台完整列表继续用原入口。
- 引文存在不等于语义支持，模型仍需本人核对。个人200份整理、2000份收藏（含已取消）；大规模库的搜索性能另测。

## 合成页面截图

![桌面信息库](library-desktop.png)

![手机信息库](library-mobile.png)

![桌面消息页](messages-desktop.png)

![手机消息页](messages-mobile.png)

![第二账号私人消息为空](second-account-mobile.png)
