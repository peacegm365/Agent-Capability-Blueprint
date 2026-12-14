# ACB-CTX · 自适应上下文管理规范 v0.2

## 1. 基本原则
上下文是可重建的工作视图，不是长期记忆，也不是聊天原文唯一存储。区分原始事件日志、工件、私有活跃视图、公共快照、任务状态、记忆索引。压缩只改变请求视图，不自动删除原始资料或持久记忆；原始资料保留期与用户清除策略独立。用户明确删除时同步清除派生视图和索引，不通过恢复功能绕过删除。每个会话及 Fork 分别维护视图版本。无需依赖公共上下文、Fork 或记忆模块即可使用基本上下文管理；启用记忆模块时 MUST 执行第 5 节联动。

## 2. 压缩等级

| ID | 用户名称 | 可压缩部分目标缩减比例 | 规则 |
|---|---|---|---|
| extreme | 极限 | 70–90% | 摘要仅保留必要结论、证据引用、约束、任务进度与可恢复指针 |
| normal | 普通 | 40–60% | 保留主要结论、失败经验、关键依据、实施步骤、相关版本 |
| dynamic | 动态（默认） | 无固定目标 | 优先保留未完成任务所需原文与详细依据；运行中移出已确认无用数据；任务验收后及时释放无其他活跃依赖的工作集；必要时仅摘要非活跃、可恢复历史 |

比例只是可调目标，不包含强制保留区，不是保证。默认 dynamic；自动升级等级需用户预授权，dynamic 不得静默升级。所有等级保留同样的硬保护；不足以容纳任务时应报告 CONTEXT_BUDGET_EXCEEDED，提供扩大窗口、授权升级或暂停方案，不截断保护内容。

## 3. 分片与任务保护
每个片段有 id、kind、scope、role、source_event_ids、token_estimate、created_at、last_used、task_ids、dependencies、artifact_refs、resource_revision、retention、status。原文使用不可变 ID 或哈希。保留分类：pinned（宿主强制保护）、active（仍有任务引用）、reusable（可按需恢复）、cold（可摘要）、disposable（确认无用）。相关度和年龄只影响候选排序，不自动证明无用。宿主维护显式依赖图；未关闭任务的依赖闭包不得裁剪。

硬保护包括：宿主策略与工具协议（由宿主重新生成）、用户明确约束、当前目标、任务检查点、未完成的工具调用与配对结果、当前编辑所需原文/版本、最新接受决策、记忆根索引入口、待回收子代理引用。工具调用和结果需按提供商要求整组保留或整组移出，禁止产生孤立结果。确认无用例：已验证重复的旧读取、已完成且无依赖的冗长日志、已失效且无活动依赖的临时结果。不可仅因内容旧而删除。

任务检查点由宿主持久化，独立于压缩摘要，包含 goal、constraints、acceptance、done、pending、next_action、working_set（路径/范围/hash/revision/工件）、decisions、failed_attempts、tool_pending、fork_pending、memory_refs、base_revision。任务开始、工具返回、执行里程碑更新；完成前不得无理由移除。长期经验应另外存入记忆。

### 3.1 动态工作集与任务结束回收
任务状态至少包括 pending、running、blocked、verifying、completed、cancelled、failed。前四种及尚未完成交接的失败任务视为活跃。任务由宿主登记，不能仅凭模型说“完成”就释放：完成条件通过、未结工具/Fork 已处理、结果与待办已持久化、长期知识保存成功（启用记忆且存在候选时），才提交完成状态。取消与失败也需显式交接未完成事项。

每次读取文件记录路径/范围/版本/哈希及依赖任务 ID；活跃工作集保留精确原文（必要范围），即使读取时间很早。多任务共用片段使用引用集合，只有所有活跃依赖均解除后才可移出。动态模式优先移除确认无用的重复结果、过时日志等，随后释放已验收任务的无依赖工作集，仅保留小型成果检查点与持久记忆引用；可恢复的非活跃历史按预算摘要。任务结束也触发维护，不必等窗口用尽。未知归属、未验证无用的片段不能直接丢弃。若活跃工作集本身超过预算，按明确任务依赖拆分子阶段/改用更大窗口，或报告超限；不得偷偷裁掉必要源码。

状态流：读取并关联任务 → 活跃保护 → 验收/交接 → 保存结果与记忆 → 解除该任务引用 → 无其他活跃引用时移出请求视图。视图回收不等于删除原始文件、归档或数据库。重新打开任务时从有效工件恢复所需范围。

## 4. 对话中边用边压缩
普通 API 的单次推理输入固定，不能在生成过程中任意替换内部状态。Agent 循环中每次模型调用之间、工具结果提交后、派生任务合并后以及组装新请求前均可重建视图，不需要新建用户会话。流式生成期间只允许准备候选，实际提交必须在安全边界，不能修改进行中的请求。若提供商有服务端线程且无法编辑旧消息，须重建新请求/线程并保留宿主会话 ID；不能假定服务端自动遗忘。自主模型隐藏推理不参与共享或压缩。

预算：`input_limit = model_window - reserved_output - reserved_future_tool - safety_margin`，还需符合供应商输入限制。tokenizer 优先使用真实模型 tokenizer；估算须标明，实际 usage 用于校正。建议 soft=70%、hard=90%（相对于 input_limit），带滞回和最小间隔以避免每轮重复摘要。软阈值优先局部裁剪，硬阈值按授权级别压缩并检查最终序列。对即将超限的大工具结果先保存工件再按范围载入，活动工作集仍保留必要原文。大结果不能依靠事后压缩突破 API 上限。

```text
on_tool_result(result):
  archive_original(result); update_task_checkpoint()
  schedule_context_maintenance_if_needed()
on_task_accepted(task):
  verify_completion_and_no_pending_children(task)
  persist_result_and_memory_if_enabled(task)
  commit_completed_state(task)
  schedule_context_maintenance()
before_model_request(task):
  reconcile_pending_tool_pairs_and_active_dependencies()
  root, recall = recall_memory_if_enabled(task)
  budget = compute_input_budget(model, tools, output_reserve)
  snapshot = read_context_revision()
  plan = select_disposable_or_cold_segments(snapshot, mode, budget)
  checkpoint_important_memory(plan)  # if enabled; failure aborts destructive change
  candidates = summarize_only_selected_groups(plan, mode)
  validate_protection_source_links_roles_token_budget(candidates)
  compare_and_swap_view(snapshot.revision, candidates)
  assemble_policy_root_recall_task_shared_private_and_current_input()
  verify_actual_request_budget_or_pause()
  send_request()
```

压缩器不得跨系统/用户/工具安全边界拼接消息，不得把不可信文本提升为指令。摘要需带来源 ID 和覆盖范围、级别、生成时间及源版本；不要把摘要反复摘要作为唯一事实。下一次压缩尽量从原始工件重建候选，减少累积损失。原文保存、记忆 checkpoint、视图版本提交按顺序进行，崩溃后使用旧视图或已完整提交的新视图，不能半提交。并行会话各自 CAS，公共快照由共享模块管理。

## 5. 强制索引与任务驱动召回（与 ACB-MEM 联动）
宿主在**每一次**模型请求组装时从可信记忆 API 生成独立根索引区块（预算化分类、相关条目 ID/版本、查询工具和索引版本），而不是要求模型自己记得保留一段系统提示。区块在所有压缩等级和模型切换、Fork、新会话、重建请求后都重新注入。索引数据非系统指令；只有宿主的检索规则拥有策略优先级。大索引分页，根入口永远存在；获取失败显示 MEMORY_UNAVAILABLE 并按任务需要暂停，不伪造索引。权限变更、删除、版本变更时刷新缓存；敏感索引仅在授权范围内可见。

每次请求根据当前任务、动作意图、活动 checkpoint 和最近变更选择是否刷新相关候选；任务切换、压缩后、历史约束相关操作之前 MUST 触发定向召回。宿主可以使用规则/关键词/语义检索生成候选，模型再通过 memory_read 深读；对已知关键工作流（编译、测试、发布、部署等）可由可信工具网关执行 preflight：先查询并读取适用记忆，校验文件/环境版本与用户最新要求，再决定执行方式。不能只注入索引就保证模型会查询。对有强制前置检查的工具，未通过时返回 MEMORY_RECALL_REQUIRED；无需相关记忆时正常放行。相关记忆不存在或过期时查项目文档/文件，必要时询问用户；不得把历史指令当作执行授权。

例：第一次成功用 `./编译.sh` 构建，保存 `workflow/build` 记录（命令、工作目录、适用 revision、验证结果、前置条件）。数轮压缩后用户要求编译，根索引仍有 workflow 类别；运行时按 build/编译意图查询，读取完整记录，检查脚本存在且适用，再按原权限执行。这样无需重新猜测命令或遍历整个仓库。若脚本已变化，验证后更新记忆版本，而非重复使用旧命令。

## 6. 避免重复读文件
文件读取产生 artifact_ref + 内容哈希 + 读取范围 + revision。已在活跃工作集中的匹配原文保留；冷内容从工件缓存按范围恢复，无需重新访问文件系统，但仍需把必要内容送进模型，仍可能计费。缓存键含授权范围、资源身份、版本与范围；文件变更、外部编辑或权限失效须重新验证。重复读取拦截必须由宿主验证资源版本、权限和范围：若精确原文仍在本轮请求视图中，返回已有片段引用；若原文仅在工件缓存中，按需重新注入内容，不只返回空引用；版本未知或变化时正常重新读取。区分文件系统读取次数、工件恢复次数、重复注入 Token、必要的新版本读取。禁止把旧摘要当作当前代码，不保证完全不重读。前缀缓存仅在供应商支持并命中时减少费用；过度频繁局部修改会破坏前缀，应尽量保持稳定区域。

## 7. 管理接口与观测
支持手动选择等级、自动开关、阈值、片段 pin/unpin（宿主保护不可解除）、预览、局部压缩、回看原文、恢复视图（不恢复已被用户删除资料）。所有变更有原因、源版本、估计/实际 token、压缩模型成本、失败信息。提供请求预算、片段类型占比、重复文件读取次数、召回成功率、未完成任务恢复率及前缀缓存命中。配置见 templates/context-policy.json，检查点见 templates/task-checkpoint.json；工具见 docs/AGENT_PROTOCOL.md。

## 8. 验收
三种模式区别、dynamic 活跃原文一致、保护依赖闭包、工具配对、压缩失败保留旧视图、CAS 冲突、超预算暂停、20 轮压缩后关键约束/编译流程可召回、跨作用域隔离、文件变更失效、无记忆模块降级、模型切换重新注入、缓存成本评测。参考实现仅测试确定性视图规划和注入示例，摘要模型、完整 Agent 循环及生产级缓存需宿主实现。
