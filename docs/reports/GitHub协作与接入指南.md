# 研路ai｜GitHub 协作与模块接入指南

目标仓库：[XIANGLONGYAN/baoyan-platform](https://github.com/XIANGLONGYAN/baoyan-platform)。更新：2026-11-03。

本次已完成：在 `D:\保研agent\baoyan-platform` 分别创建 `feat/profile-intake` 和 `feat/mentor-matching`，完整接入原版问卷和导师工作台，提交、推送并通过 PR #4、#5 合并 main。真实联调修复通过 PR #6 接入。合并后由 Actions 自动部署；最后验收结果以 `docs/project-state.md` 为准。

## 这几个词分别是什么意思

| 术语 | 在这次协作中是什么意思 |
|---|---|
| Repository／仓库 | 两人共同维护的网站源码与提交历史 |
| 主分支 | 团队稳定版本；实际可能叫 main、master 或其他名称，需读取仓库确认 |
| Feature branch／功能分支 | 从约定基线分出来的开发线，例如 `feat/profile-intake`；在这里加入你的功能 |
| Commit／提交 | 在本地保存一次有说明的代码改动；还没有上传到 GitHub |
| Push／推送 | 将本地分支的提交传到 GitHub，让同伴能看到 |
| PR／Pull Request | 请求同伴检查并合并你的分支。GitLab 常叫 MR／Merge Request，这次使用 GitHub 的 PR |
| Merge／合并 | 将审阅后的功能纳入目标分支 |
| Deploy／部署 | 把代码构建并运行到网站服务器。它与合并是两个步骤，仓库也可能配置合并后自动部署 |

流程：**读取共同仓库 → 建功能分支 → 接入代码 → 本地验证 → 推送分支 → 创建草稿 PR → 审阅与修改 → 合并 → 部署并验收。**

## 一、先把协作权限准备好

1. 同伴将你的 GitHub 账号添加为仓库 collaborator，并给予相应代码写入权限；你接受邀请。
2. 如果由 Codex 操作，还要让当前 Codex GitHub 连接获得该仓库权限。浏览器已登录网站管理员、GitHub 网页可访问、Codex 能读写仓库是三种不同权限。
3. 确认团队的目标分支，以及推送／PR／合并是否会触发预览或生产部署。

当前检查：Codex GitHub连接器仍返回404，但本机Git交互授权后fetch和push已成功，已通过本机授权身份创建并合并功能PR。旧的C盘成果目录不是Git仓库；实际协作在D盘克隆仓库进行。浏览器登录、Git凭据和连接器权限需分别判断。

## 二、将共同仓库取到本地，再建分支

以下是操作示意，取得权限后由助手按真实仓库核对执行。使用团队实际基线分支，不能盲目假定为 main。

```powershell
git clone https://github.com/XIANGLONGYAN/baoyan-platform.git
cd baoyan-platform
git remote show origin
git status
git switch -c feat/profile-intake
```

克隆通常检出仓库默认分支；如果团队约定从其他分支开发，应先切到该基线再创建功能分支。已有合适检出时复用，不重复克隆。

原 `baoyan-survey` 保留为已有成果来源。先读共同仓库的 README、AGENTS.md、依赖、路由、账号、存储与部署配置，再迁移必要代码；不要把整个旧项目和共同网站互相覆盖。

## 三、这次具体要接入什么

| 接入项 | 要解决的问题 | 最小验收 |
|---|---|---|
| 页面入口与界面 | 问卷、档案、导师匹配如何进入现有工作台 | 登录后能从明确入口进入，返回导航正常 |
| 用户身份 | 网站账户如何对应画像、报告与运行凭证 | 两个测试账户只能读写各自数据；管理员权限单独定义 |
| 确认画像与版本 | 继续使用确认字段，避免两个系统分别维护不同画像 | 保存得到明确 revision；下游接到相同版本与摘要 |
| 推荐后端 | 当前 Node／LangGraph 工作流如何运行在现有部署中 | 启动、查询、失败重试、恢复与超时可验证 |
| 数据持久化 | 当前本地 FileStore／SQLite 与线上存储如何衔接 | 重启和重新部署后档案／报告仍可读取；并发按实际部署验证 |
| 模型与研究证据 | 真实调用、引用检查和两位导师样本如何上线 | 无密钥时状态明确；不把样本目录说成全国发现能力 |
| 修订与反馈 | 修改画像后新旧报告如何关联 | 新版本触发对应推荐；旧报告与反馈保持原来源 |

建议先实现一条完整链路：**已有账号登录 → 确认画像 → 保存版本 → 生成匹配 → 查看双方依据 → 修订画像 → 查看新旧报告。** 论文、就业探索、邮件等扩展按实际依赖另定顺序。

具体采用同进程改造、独立 Node 服务加反向代理，还是其他部署方式，需读到共同仓库后决定。不能仅凭线上首页或响应头确定技术架构。

## 四、验证后提交，再推送功能分支

提交前查看 `git status` 和 `git diff`，逐项暂存需要的源码、锁文件、配置模板及说明。初次迁移避免未经检查直接 `git add .`。

```powershell
git status
git diff
```

使用 `git add` 加入已检查的实际文件路径，然后检查暂存区：

```powershell
git diff --cached
git commit -m "feat: integrate confirmed profiles and mentor matching"
git push -u origin feat/profile-intake
```

`.env`、`.local`、个人简历、档案／运行凭证、数据库与运行日志、`node_modules` 不提交。依赖声明和锁文件应提交，密钥使用服务器环境配置。用于汇报的 ZIP 不替代源码迁移，也不作为网站运行代码。

## 五、创建 PR，让同伴审阅

推送后，在 GitHub 仓库点击 **Compare & pull request**；若无提示，可在 Pull requests 中新建：

- **base**：团队约定要合入的目标分支。
- **compare**：`feat/profile-intake`。
- 尚在联调时选择 **Draft pull request**；准备好后再标记为可审阅。
- 标题写新增行为；正文写解决的问题、如何使用、验证结果、部署依赖与已知限制。

建议标题：`接入确认画像与导师研究匹配流程`。

PR 正文至少包含：登录用户如何进入、画像与报告版本如何关联、已跑通哪些检查、仍需哪些环境配置、当前仅两位导师样本的范围。未运行的检查写“未运行”，不要套用旧项目测试通过数。

同伴提出修改后，继续在**同一分支**修改、提交和推送，PR 自动更新，无需每次另开一个 PR。合并与生产部署按团队约定执行；生产验收仍需使用真实部署环境完成。

## 本次已完成与后续协作

- 默认基线为main，PR检查通过后合并，再自动部署；个人分支不会自动发布。
- 问卷与导师两个功能分别经PR #4、#5入库，联调修复经PR #6—#8提交。相同功能的修改继续推送原PR；PR合并后出现的新修复再建短期分支。
- 完整后端297项、前端类型/构建通过。线上合成账号已验证问卷保存、DeepSeek辅助、导师真实报告、同版本复用和用户隔离；最新发布结果见docs/project-state.md。
- 密钥经GitHub加密Secret进入服务器私有环境，未写入Git。网站账号、Git凭据、连接器权限分别管理；连接器404不妨碍已授权的Git工作流。
- 后续重点：真实学生试填、导师覆盖与内容评测、私有导师状态备份恢复、故障与并发验证、明确维护责任。

下次独立操作时：先切回main并pull，再新建feature；只加入本功能文件，检查差异和必要测试后commit、push、建PR。不要把已合并分支继续用作新功能基线，也不要直接push未经检查的功能到main。

参考：[GitHub 官方：创建 Pull Request](https://docs.github.com/en/pull-requests/how-tos/create-pull-requests/creating-a-pull-request)。
