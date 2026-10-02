# GitHub仓库配置

骨架检查的Actions模板保存在 `docs/automation/check-scaffold.workflow.yml`。当前GitHub登录授权缺少workflow权限，因此模板尚未放入 `.github/workflows`，没有启用远程自动检查。

本地可运行 `python3 scripts/check_scaffold.py`。以后具备所需权限时，再将模板放入工作流目录；它只检查骨架一致性，不访问真实数据或部署应用。

实际业务实现后再增加应用与集成测试。
