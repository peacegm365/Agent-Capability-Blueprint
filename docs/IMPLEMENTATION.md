# 实施指南：从独立记忆到协作运行时

本文给出推荐实现顺序和可替换组件。适配任何目标系统时，先调查真实代码；下文类名为建议接口，不是特定项目的源码位置。

## 1. 宿主接入前调查

定位并记录：会话/项目/分组实体与 ID；模型消息构建入口；上下文压缩触发点；工具注册/执行/权限链；多模型配置；会话取消与恢复；数据库和迁移方式；文件操作执行器；现有记忆和插件系统。建立现有行为回归测试，避免重复造轮子。若宿主已有等价实现，则通过 adapter 复用。

建议分层：`domain`（不可依赖 UI/LLM）、`storage`（DAO、迁移、事务）、`runtime`（上下文与 Fork）、`tools`（权限网关）、`integration`（现有消息/会话适配）、`ui`（可视化与用户控制）。不要假定宿主支持某种具体库。

## 2. Phase 1 — 独立持久记忆

### 2.1 存储与索引

优先复用已有数据库，可根据运行环境选择 SQLite、PostgreSQL 或其他支持事务与并发控制的持久化存储。参考 `schema/storage.sql`；它使用普通 SQLite，便于跨平台执行。索引字段包含作用域、分类、状态、更新时间；全文搜索可另加 FTS5（取决于宿主 SQLite 构建是否支持），不支持时先使用参数化关键词匹配。向量索引不是 MVP 必需；启用前需考虑本地模型、隐私、成本及重建流程。

事务示意：

```text
begin write transaction
  select record by authorized scope + id
  assert record.version == expected_version and not user_locked
  update record where id + scope + version match
  assert affected_rows == 1
  insert immutable version snapshot and audit reason
  update search projection if used
commit
```

关系端点需同作用域或已获授权。索引可重建，记录与版本表是事实来源。全文索引与软删同步；备份需包含附件和元数据。启用外键；适用时启用 WAL、busy timeout；数据库写入不跨网络等待。用户可查看记忆、锁定、编辑、软删、恢复、导出及清除。默认不允许 AI 物理删除。

### 2.2 工具与消息组装

宿主为每个模型调用绑定可信 `ActorContext(owner, project, group, session, capabilities)`。参数校验、范围限制、秘密检测和审计发生在网关，非模型提示词。工具签名见协议。

每次组装模型请求：注入简短记忆入口（类别索引/查询方式），针对当前用户任务检索少量候选；模型自行深读。候选排序可结合关键词、类型、更新时间、重要度、相关源码 revision；禁止低重要度触发自动删除。推荐配置仅为起点：根索引 800 tokens，首次候选 8 条，详情加载预算 4K tokens，按模型窗口调整。

```text
build_request(session, task):
  actor = resolve_trusted_actor(session)
  prefix = stable_host_policy_and_tools(actor)
  root = memory.root_index(actor, budget=config.index_budget)
  shared = context.snapshot_or_delta(actor, session.cursor)
  recall = memory.search_relevant(actor, task, budget=config.recall_budget)
  local = private_history(session, remaining_budget)
  return assemble_with_untrusted_data_boundaries(prefix, root, shared, recall, local, task)
```

### 2.3 压缩保护

在现有摘要生成前增加 MemoryCheckpoint：读取未处理消息范围，提取重要候选，去重并事务写入，成功后更新 checkpoint，再压缩。模型提取可失败或遗漏，不能声明绝对无损；原始记录独立归档。若写入失败，暂停不可逆丢弃，提示用户或降级为仅截断模型临时请求而保留本地原文。压缩后根索引入口、当前任务和已确认约束必须重新可见。

验收：重启/新会话检索相同记录；执行 20 次模拟压缩后数据库记录及版本未意外变化；修改冲突、锁定、软删恢复、索引重建通过测试。

## 3. Phase 2 — 公共上下文

每组使用事件表和序号分配器，SQLite 单库可通过短事务读取/更新 group counter；分布式实现需数据库原子计数或流服务。每次发布产生稳定事件 ID 与幂等键。投影初版可按事件折叠，后续每 N 条创建快照，快照包含 through_seq。新会话加载快照与增量；已有会话仅获取游标后增量。UI 可显示更新，但不自动触发模型调用。

```text
sync(session):
  snapshot = load_snapshot_if_cursor_expired(session.scope)
  events = read_events_after(snapshot.seq or session.cursor)
  assert no_gap(events)
  apply_to_local_projection(events)
  persist_cursor_after_success()
```

公共上下文只存目标、公开分析、决策、任务与摘要。文件/日志保存为引用。角色和命令来自宿主可信通道，公共事件不能改变权限。用户选择协作成员前，普通同组会话只是共享数据，不自动接收执行任务。

## 4. Phase 3 — Fork 运行时

1. 父会话调用 fork_agent，网关检查并发数、深度、剩余预算和工具权限。
2. 固化公共序号、私有上下文选择范围、模型配置及记忆授权；记录不可变快照引用，不复制全量数据库。
3. 创建 queued 记录，任务执行器领取后进入 running；派生 Agent 使用独立消息流和预算。
4. 完成后生成结构化结果与证据，状态进入 succeeded/failed。取消请求传递给模型流、工具和子进程，确认结束后标 cancelled。
5. 父会话获取结果、验证并执行 fork_close；仅在终态且确认结果版本时回收运行资源。异常退出使用宿主回收器，避免孤儿。

宿主建议使用与界面生命周期解耦的结构化并发任务域，父任务负责取消派生任务，持久数据库记录用于恢复；不要仅依赖界面生命周期。具体后台任务执行与资源管理机制按运行平台实现。多个文件修改代理优先使用隔离 worktree 或明确文件租约；禁止所有代理无约束写同一文件。

## 5. Phase 4 — 协作调度器

调度器是持久状态机，模型负责建议，宿主负责权限、状态、预算和任务 DAG。单会话始终可以独立运行。协作入口可让用户选择参与会话或由宿主推荐，明确预算上限、最大轮数和超时。

```text
run_round(round):
  assert budget_and_deadline_remaining()
  analysis_tasks = assign_disjoint_analysis_questions(round.goal)
  dispatch(analysis_tasks, read_only=True)
  analyses = await_barrier_or_apply_timeout_policy()
  decision = reconcile_with_evidence_and_acceptance(analyses)
  commit_decision_and_version(decision)
  execution_dag = build_tasks_with_dependencies_and_write_sets(decision)
  while has_ready_tasks(execution_dag):
      dispatch_with_leases_and_budget(ready_tasks)
      collect_and_validate_results()
  assert all_required_tasks_terminal_or_pause()
  results = integrate_and_test()
  publish_round_result(results)
  if acceptance_met(results): finish()
  elif remaining_budget(): start_next_round()
  else: pause_with_diagnostics()
```

关键设计：阶段变更采用 CAS；轮次重启先对账实际任务与外部副作用；任务失败标记阻塞依赖；超时不算成功；冲突解决可由协调会话提供建议，但关键权限和最终状态由宿主执行。分析阶段不要复制完整推理到每个会话。每轮只共享结构化结果与证据；独立任务结果由父会话先验收。

## 6. 建议默认配置

见 `templates/config.json`。所有数字为初始建议，不是测试最优值。根据模型、上下文窗口、预算和设备调整。若 provider usage 缺失则标记未知，不伪造费用。UI 至少显示：分组记忆树、共享事件/快照、私有会话列表、父会话子代理列表、任务/轮次状态、费用/Token、暂停/取消、记忆来源与历史。用户应能关闭协作但保留记忆能力。

## 7. 测试矩阵

| 范围 | 测试 | 预期 |
|---|---|---|
| 存储 | 创建、重启、读取 | ID、正文、版本一致 |
| 压缩 | 反复压缩及模拟写入失败 | 已提交记忆不变；失败保留原文 |
| 作用域 | 同项目同组、同项目跨组、跨项目、跨用户 | 仅授权范围可见，连计数也不泄漏 |
| 并发 | 两会话以相同版本修改 | 一次成功，另一次 VERSION_CONFLICT |
| 删除 | 锁定、软删、恢复、用户彻底清除 | 权限正确，索引及派生资料同步 |
| 搜索 | 重建索引、分页、中文检索 | 结果范围正确，无重复或漏页（静态快照） |
| 事件 | 并发发布、重试、旧游标、重启 | 顺序、幂等、快照恢复正确 |
| Fork | 创建、成功、失败、取消、超时、父退出 | 可回收，不越权，不留下后台工具 |
| 调度 | 慢代理、依赖失败、资源冲突、预算耗尽 | 可暂停/降级，不死锁、不假完成 |
| 安全 | 记忆提示注入、秘密、越权参数、恶意工具输出 | 不执行数据内指令，不扩大权限 |
| 迁移 | 老版数据升级、失败恢复 | 数据不丢失，版本可诊断 |

参考代码仅覆盖部分本地存储和 Fork 状态检查；其余为未来集成测试要求。

## 8. 可重复的性能评估

选取相同项目 revision、相同任务与验收测试、相同模型/采样参数/工具配置、相同上下文预算。比较 A 单会话无持久记忆、B 单会话有记忆、C 传统子代理、D ACB 持久会话+可选 Fork。每组多次独立重复；冷缓存与热缓存分开；模型服务波动记录。采集端到端耗时、成功率、实际费用、输入/缓存/输出 Token、工具重复读取率、代码返工、约束召回率、误召回与冲突次数。报告均值/中位数和分布，不只挑成功案例。若并行质量收益无法覆盖额外费用，则降低并发或回退单会话。

## 9. 发布清单

提供数据库迁移与备份恢复方案、工具权限清单、配置文档、功能测试与实测指标、已知限制、用户数据管理方式、宿主许可证兼容性说明。实现细节变化时同步更新规范版本和模板。不要将示例中的工具命名视为不可变 API。

## 10. 独立上下文管理模块实施

参见 [ACB-CTX](../modules/context/SPEC.md)。先引入消息分片和原文工件引用，再增加任务检查点与依赖图，随后实现三种模式、版本化压缩计划、工具边界维护与预算检查。启用记忆时由请求组装器强制注入最新授权索引，并对任务切换、压缩、关键工作流建立召回钩子。先使用确定性裁剪，再增加摘要模型；摘要费用与重读费用一起评测。使用 fake summarizer 测试保护和回退，再以真实任务执行验证语义保持。宿主未集成记忆时应可运行基础管理但明确无长期召回。

动态模式的宿主接入应建立文件工作集引用计数：每次读取登记任务和精确资源版本；任务验收成功并提交结果/记忆后解除引用；只回收零活跃引用且确认无用的片段。工具网关检查同版本同范围原文是否仍在当前视图，或可从授权工件恢复。失效时正常重新读取。默认动态，不在空间不足时擅自升级。
