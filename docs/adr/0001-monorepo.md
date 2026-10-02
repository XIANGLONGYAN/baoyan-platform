# 主仓库与模块边界决策

日期：2026-10-02；建仓确认：2026-10-03。状态：用户已确认采用单主仓库，已创建私有仓库XIANGLONGYAN/baoyan-platform；业务模块边界与目录层级仍未定案。此前固定七模块方案已撤回。

## 背景

小红书情报、导师推荐、材料和面试服务于同一批用户，共享档案与证据，并需要在快速迭代时同步修改接口。用户要求先规划整个GitHub仓库的组成，再接入不同模块。

## 决策

采用一个主仓库。网页、API、worker与业务模块统一版本管理，运行进程可以分别部署。先实现模块化后端，不要求每个模块都是独立网络服务。

代码以明确接口和数据责任建立边界；跨功能编排的位置由实际工作流决定，不预设workflows目录或独立contracts包。第三方MCP和需要修改的外部项目保留独立上游或fork。

## 取舍

优势是一次变更可以同时更新接口、调用方和页面，并检查完整任务链。代价是必须维护依赖纪律，公共层改动会影响多个模块，CI后续需要识别这些依赖。

满足独立开源、访问权限隔离、独立团队发布或独立产品经营等实际需求时，再将模块抽出仓库。单独扩容或使用不同语言本身不要求拆仓库。

## 相关官方参考

- [LangGraph编排与持久化](https://docs.langchain.com/oss/python/langgraph/overview)
- [GitHub Actions路径条件](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onpushpull_requestpull_request_targetpathspaths-ignore)

参考只说明工具能力，仓库边界与阶段划分是针对本产品作出的设计选择。
