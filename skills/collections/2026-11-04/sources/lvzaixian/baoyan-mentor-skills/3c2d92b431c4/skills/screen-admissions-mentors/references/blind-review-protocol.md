# 盲审协议

盲审只用于降低姓名、单位和声誉对审核的影响；它不产生招生或联系结论。

第一遍 reviewer 只接收 `pass1-input.json` 与 `pass1-prompt.md`。其中不得出现姓名、`mentor_key`、学校或院系、职称、URL、邮箱、方向自由文本、声誉、分数、申请层次或任何筛选/通信状态。`identity-map.json`、`manifest.json` 和泄漏扫描结果都不交给第一遍 reviewer。

`user_constraints` 的任意原文都不传给第一遍；`pass1-input.json` 只保留三个固定类别的 `constraint_counts`，表达各类约束数量而不携带任何自由文本。

每个可进入盲审的 claim 必须有受控 `blind_tags`，仅允许 `constraint`、`freedom`、`graduation`、`internship`、`communication`、`guidance`、`resources`。tag 是抽象类别，不得编码身份、方向、声誉、排名、地址、邮箱或 URL。第一遍只根据匿名约束、证据强度和未知项提出核实问题；第二遍才在私有环境恢复身份，并把建议与真源逐项核对。

身份映射是运行时私有产物：以 `0600` 权限原子写入，不进入 Git、日志、错误回显、合成 fixture 或 reviewer 输入。构建失败时保持旧成功包不变，不留下半写暂存目录。窄 `manifest.json` 只可记录输入/配置/产物哈希、随机化证明、泄漏检查结论和 reviewer 禁止接收项；不得含身份内容、原始 nonce 或通信事实。
