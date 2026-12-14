# Agent Capability Blueprint (ACB)

[简体中文](README.md) | [MIT License](LICENSE)

A framework-neutral reference specification for persistent agent memory, scoped shared context, peer-session coordination, and ephemeral forked agents. It is a design template with a small executable SQLite/Python example, not a complete agent runtime or a host-specific integration. It is intended for any AI agent or developer to study, adapt, and selectively implement, regardless of framework, language, model provider, or platform.

## Principles

- **Durable memory:** store important facts, constraints, decisions, and evidence outside the model context window. No automatic expiry or deletion during context compaction; authorized explicit mutation/deletion is supported.
- **Progressive recall:** browse a compact root index, categories, summaries, full records, and evidence; search and follow links on demand.
- **Scoped public context:** persistent sessions share a public event stream only within the same project AND group by default. Private conversation context remains isolated.
- **Optional peer coordination:** assign analysis responsibilities, analyze in parallel, consolidate decisions, assign execution tasks, execute, synchronize results, and repeat. Idle peers need not participate.
- **Session-local forks:** a parent session may spawn temporary agents with a selected context snapshot and limited capabilities. It collects results and explicitly closes them. A fork is not a persistent peer session.
- **Cost-aware execution:** reuse durable knowledge, use compact stable prefixes and incremental event delivery, avoid duplicated work, and measure actual provider costs.

## Getting started

Read [AGENTS.md](AGENTS.md), [the normative specification](docs/SPEC.md), [the implementation guide](docs/IMPLEMENTATION.md), and [the tool protocol](docs/AGENT_PROTOCOL.md). Detailed specifications are currently written in Simplified Chinese. The schema and examples use language-neutral identifiers.

```sh
python -m unittest discover -s reference -p 'test_*.py' -v
python reference/demo.py
```

The sample implements a subset of local storage and lifecycle behavior. It does not call models or implement an actual scheduler, secure multi-tenant runtime, or host integration. Shared storage does not grant access to hidden model reasoning or guarantee provider-side prompt-cache reuse. See the Chinese README and specification for limitations.

## License

MIT. Preserve the copyright and permission notices when redistributing substantial portions. Host projects, model services, and dependencies retain their own licenses.

## Modular capability catalog

ACB is an extensible reference blueprint, not a new Agent runtime. Modules may be adopted independently subject to their declared dependencies. See [module manifest](modules/manifest.json) and [core contract](modules/core/README.md).

- ACB-MEM: persistent indexed memory.
- [ACB-CTX](modules/context/SPEC.md): extreme, normal and dynamic compaction; selective context maintenance between model calls; active working-set protection and verified task completion cleanup; mandatory per-request memory index injection and task-driven recall when memory is enabled.
- ACB-FORK: temporary parent-owned agents.
- ACB-SHARE: group-scoped public context.
- ACB-ORCH: collaborative analysis, decision, execution and verification.

Future capabilities can be registered without changing existing module contracts. The local reference is partial; no real model calls or production runtime are included.
