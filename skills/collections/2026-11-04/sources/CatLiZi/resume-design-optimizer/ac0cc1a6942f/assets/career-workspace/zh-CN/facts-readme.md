# 职业事实库

本目录是简历与申请材料的内部事实权威，不是公开作品集，不应上传到公共仓库。

## 材料入口

- 可把新材料放入 `inbox/`，也可以只在 `material-index.csv` 中登记原始路径。
- 大文件或敏感文件优先登记原路径，不要无意义复制。
- 移动、复制或重命名用户原始文件前必须取得授权。
- 姓名、电话、邮箱、照片、签名、身份证明和详细地址放在 `private/`。
- 在 `material-index.csv` 中记录 SHA-256、字节数、观察日期以及 `reference` 或 `copy` 摄取方式。文件内容变化时创建新材料修订，并用 `supersedes` 关联旧行，不静默覆盖。

## 更新规则

每次收到新事实或材料时：

1. 分配稳定的证据 ID；
2. 在 `evidence-ledger.csv` 中记录来源和状态；
3. 更新 `career-profile.md` 和 `material-index.csv`；
4. 在 `change-log.md` 中追加变更；
5. 在根目录 `project-state.md` 中把受影响的简历版本标记为过期。

高价值待确认问题写入 `pending-questions.md`，披露授权写入 `disclosure-rules.md`，强主张风险写入 `claim-risk-register.csv`。

材料索引建议枚举：`status=new|indexed|reviewed|superseded|excluded`、`ingest_mode=reference|copy`、`confidentiality=public|private|confidential|restricted`、`pii_level=none|low|high`、`extract_status=not-requested|pending|complete|failed|unsupported`。

统一使用 `verified-artifact`、`user-confirmed`、`inferred`、`missing`。不得把推测内容静默升级成对外事实。
