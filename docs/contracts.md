# 接口格式与生成方案

业务边界尚未确定，当前contracts文件都是讨论草案。任务接口和状态用于讨论交互，不是已实现API，也不要求未来所有功能采用同一后台任务模型。

## 先评估后端生成

若采用FastAPI，优先让后端请求/响应模型生成OpenAPI，再生成TypeScript客户端，明确字段来源。参考[官方模板脚本](https://github.com/fastapi/full-stack-fastapi-template/blob/master/scripts/generate-client.sh)和[SDK生成指南](https://fastapi.tiangolo.com/advanced/generate-clients/)。

独立共享包适合多个服务或客户端稳定复用。Dify的[packages/contracts](https://github.com/langgenius/dify/blob/main/packages/contracts/package.json)同样从后端规格生成；这个目录名不意味着手写另一套API字段。

## 现有草案

modules.json为空，没有已确定或已实现的模块；原候选见docs/proposals/module-candidates-2026-10-02.json。小红书请求和记录Schema仅作首条流程样例。名称格式开放不等于后端可执行任意能力。

任务快照、事件、错误与结果仍需实际交互验证。首次实现时选唯一来源，迁移或生成其他格式，避免同时手工维护JSON Schema、Python模型和TypeScript类型。

## 保留的语义约束

- 用户身份与资源归属由服务端校验。
- 长任务有可追踪状态和已保存结果，浏览器断开不丢失任务。
- 登录失效、等待输入、取消和重试有明确行为，状态名称与数量按实现决定。
- 外部调用有范围和预算，重复执行不重复写入结果。
- 来源、历史经验和核验结论保留出处与时间，访问token不进入公开结果。
- 学生档案及材料记录版本关系。

这些约束独立于目录名和模块数量。进一步接口划分在首个可运行流程中确定。
