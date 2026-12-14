"""Deterministic context-view example; host supplies verified metadata and archives.
No LLM summarizer, tokenizer, or provider message adapter is included.
"""
from dataclasses import dataclass
from hashlib import sha256

MODES = {'dynamic', 'normal', 'extreme'}

@dataclass(frozen=True)
class Segment:
    id: str
    text: str
    tasks: tuple = ()
    dependencies: tuple = ()
    retention: str = 'unknown'
    pinned: bool = False
    # Tool message pairs/groups must have matching group IDs.
    atomic_group: str = ''

@dataclass(frozen=True)
class Task:
    id: str
    status: str = 'running'
    checkpoint_saved: bool = False
    verified: bool = False
    pending_tools: int = 0
    pending_forks: int = 0

    @property
    def released(self):
        return (self.status in {'completed','cancelled','failed'} and
                self.checkpoint_saved and self.verified and
                not self.pending_tools and not self.pending_forks)


def plan_view(segments, tasks, mode='dynamic'):
    """Return kept original segments and IDs eligible for removal.
    Normal/extreme additionally identify cold summary candidates; never fabricate summaries.
    All modes use the same conservative dependency/atomic-group protection.
    """
    if mode not in MODES:
        raise ValueError('INVALID_MODE')
    segments = tuple(segments)
    by_id = {s.id:s for s in segments}
    if len(by_id) != len(segments):
        raise ValueError('DUPLICATE_SEGMENT')
    states = {t.id:t for t in tasks}
    def released(s):
        return bool(s.tasks) and all(t in states and states[t].released for t in s.tasks)
    protected = {s.id for s in segments if s.pinned or s.retention in {'pinned','unknown'} or
                 (s.tasks and not released(s))}
    # Unclassified non-disposable segments cannot be assumed safe to discard.
    removable = {s.id for s in segments if s.retention == 'disposable' or
                 (released(s) and s.retention in {'working_set','temporary'})}
    summary = {s.id for s in segments if s.retention == 'cold'} if mode != 'dynamic' else set()
    # Keep anything not proven removable; protect all its dependencies, transitively.
    protected |= set(by_id) - removable - summary
    while True:
        expanded = set(protected)
        for sid in protected:
            s = by_id[sid]
            for dep in s.dependencies:
                if dep not in by_id:
                    raise ValueError('MISSING_DEPENDENCY')
                expanded.add(dep)
            if s.atomic_group:
                expanded.update(x.id for x in segments if x.atomic_group == s.atomic_group)
        if expanded == protected:
            break
        protected = expanded
    # A group may be removed only if every member can be removed. Never propose
    # partial tool-group summaries in this minimal planner.
    for s in segments:
        if s.atomic_group and s.id in summary:
            protected.update(x.id for x in segments if x.atomic_group == s.atomic_group)
    # Re-run dependency closure after the additional group protection.
    while True:
        expanded = set(protected)
        for sid in protected:
            s = by_id[sid]
            for dep in s.dependencies:
                if dep not in by_id:
                    raise ValueError('MISSING_DEPENDENCY')
                expanded.add(dep)
            if s.atomic_group:
                expanded.update(x.id for x in segments if x.atomic_group == s.atomic_group)
        if expanded == protected:
            break
        protected = expanded
    dropped = removable - protected
    return {'kept': tuple(s for s in segments if s.id not in dropped),
            'dropped': tuple(s.id for s in segments if s.id in dropped),
            'summary_candidates': tuple(s.id for s in segments if s.id in summary-protected),
            'summary_mode': mode if mode != 'dynamic' else None}


class ArtifactCache:
    """Exact range and version only. Trusted host must verify current access and revision."""
    def __init__(self):
        self.data = {}

    def put(self, scope, resource, revision, line_range, text):
        if not revision:
            raise ValueError('UNKNOWN_REVISION')
        key = (scope,resource,revision,tuple(line_range))
        self.data[key] = (text,sha256(text.encode()).hexdigest())
        return self.data[key][1]

    def get(self, scope, resource, verified_revision, line_range, authorized):
        if not authorized or not verified_revision:
            return None
        return self.data.get((scope,resource,verified_revision,tuple(line_range)))


def memory_block(store, actor, workflow=None, category_limit=20, recall_limit=4):
    """Rebuild the index and optional workflow records on every invocation.
    Category count/record limits are illustrative, not token budgets.
    """
    index = store.index(actor)
    hits = store.search(actor,category='workflow/'+workflow,limit=recall_limit) if workflow else []
    return {'index':index[:category_limit], 'more_categories':len(index)>category_limit,
            'tools':['memory_index','memory_search','memory_read'],
            'records':[store.read(actor,h['id']) for h in hits]}
