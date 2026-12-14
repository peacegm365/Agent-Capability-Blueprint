# 模板数据

所有 JSON 均为示例，不是用户真实数据，也不是完整 JSON Schema。ID、路径、时间、预算均为占位示例。将字段映射到宿主模型后，按 `docs/AGENT_PROTOCOL.md` 实施参数校验及权限验证。`round.json` 的执行任务只是预期结构，实际运行中必须在分析汇总并决策后才生成和调度。

`context-policy.json` 定义三种模式、默认动态及完成回收；`task-checkpoint.json` 定义任务状态、活跃工作集、验证与结果引用；`module.json` 用于新增能力模块。
