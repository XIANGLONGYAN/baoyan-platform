---
name: construction-contract-ii-update
description: Lexmage 《建设工程施工合同司法解释（二）》开源技能套件更新器。用户说“更新建工解释二技能”“检查建工解释二知识库更新”“同步最新法源”“升级施工合同司法解释二套件”“回滚建工解释二技能”或显式调用本技能时使用。定向检查 GitHub 仓库、本地八个 Skill、共享知识库和最高人民法院官方来源，执行外置备份、更新验证及失败回滚；不更新其他 Skill，不静默改写法律结论。
---

# 《建工解释二》自动更新

## 原则

把“自动”理解为用户触发后自动完成检查、备份、定向安装和验证。不创建后台任务，不定时联网，不在用户不知情时覆盖文件。

用户状态、官方页面指纹和快照保存在 `~/.construction-contract-ii/`，不得放回 Skill 目录，避免重新安装时丢失。

## 开始前读取

1. 读取 [更新清单](references/update-manifest.json)。
2. 读取 [自动更新架构](references/auto-update-pattern.md)。
3. 读取相邻总控 Skill 的 `../construction-contract-ii-router/references/version.md`。

## 检查更新

运行：

```bash
python3 scripts/manage_update.py check
```

同时检索最高人民法院及其他有权机关官方网站，确认是否存在清单之外的新司法解释、修改决定、答记者问、指导性案例、典型案例或其他正式材料。

只报告：

- 本地版本和 GitHub 版本；
- 是否存在可安装的新版本；
- 五个官方基准页面是否变化；
- 是否发现清单之外的新官方材料；
- 可选作者知识库是否存在差异。

检查更新不得写入 Skill 或法律知识库。

## 更新代码和仓库内知识

用户明确要求“更新到最新版”时，运行：

```bash
python3 scripts/manage_update.py update-code
```

该命令必须自动完成：

1. 将八个 Skill 备份到 `~/.construction-contract-ii/backups/`；
2. 只执行清单中锁定本仓库的安装命令；
3. 验证八个 Skill、23条精解、6个案例规则卡和法源索引；
4. 更新失败时恢复刚才的快照。

不得使用可能更新其他 Skill 的无范围全局更新命令。

## 处理官方法源变化

网页指纹变化只代表“需要审查”，不代表法律规则已经变化。必须：

1. 排除网页导航、排版、时间戳等噪声；
2. 核验文件名称、文号、公布日期、施行日期和法律效力；
3. 区分正式规范、解释性材料、指导性案例和普通个案；
4. 判断受影响的条文、规则卡、争议边界和角色建议；
5. 通过仓库修改和 Pull Request 更新知识库；
6. 验证通过后再运行 `python3 scripts/manage_update.py record-official` 记录新基线。

不得直接把网页全文自动覆盖到知识库。

## 维护者同步作者知识库

只有维护者明确配置环境变量 `CONSTRUCTION_CONTRACT_II_AUTHOR_KB` 时，才允许运行：

```bash
python3 scripts/manage_update.py sync-local
```

同步源必须是维护者有权公开的内容，不得包含客户材料、商业课件、付费出版物或未授权全文。

## 回滚

用户明确要求回滚并选定快照后运行：

```bash
python3 scripts/manage_update.py rollback <快照编号>
```

只恢复本套件八个 Skill。不得扩展到其他 Skill 或用户案件文件。

## 输出

说明更新前后版本、GitHub 仓库、变化文件、官方法源状态、快照编号和验证结果。没有更新时直接说明已是当前版本。
