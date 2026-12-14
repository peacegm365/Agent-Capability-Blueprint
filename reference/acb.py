"""Small local reference, not an authenticated service or LLM runtime."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import json
import sqlite3
import uuid


def now():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return str(uuid.uuid4())


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


class ACBError(Exception):
    pass


@dataclass(frozen=True)
class Actor:
    # Trusted host-side identity. Never construct this from model arguments.
    owner: str
    project: str
    group: str
    session: str

    @property
    def scope(self):
        return (self.owner, self.project, self.group)


SCOPE = 'owner_id=? AND project_id=? AND group_id=?'
KINDS = {'fact', 'constraint', 'decision', 'preference', 'experience', 'hypothesis'}
EVENTS = {'analysis.published', 'task.progress', 'task.completed', 'task.failed'}
TERMINAL = {'succeeded', 'failed', 'cancelled'}


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript((Path(__file__).resolve().parents[1] / 'schema/storage.sql').read_text())

    def close(self):
        self.db.close()

    @contextmanager
    def write(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def register_session(self, actor):
        with self.write():
            self.db.execute('INSERT OR IGNORE INTO session(id,owner_id,project_id,group_id,created_at) VALUES(?,?,?,?,?)',
                            (actor.session, *actor.scope, now()))
            self._actor(actor)

    def _actor(self, actor):
        row = self.db.execute(f'SELECT id FROM session WHERE id=? AND {SCOPE}', (actor.session, *actor.scope)).fetchone()
        if row is None:
            raise ACBError('FORBIDDEN')

    def _memory(self, actor, mid, include_deleted=False):
        self._actor(actor)
        row = self.db.execute(f'SELECT * FROM memory WHERE id=? AND {SCOPE}', (mid, *actor.scope)).fetchone()
        if row is None or (row['status'] == 'deleted' and not include_deleted):
            raise ACBError('NOT_FOUND')
        return dict(row)

    def _record_version(self, row, actor, reason):
        self.db.execute('INSERT INTO memory_version VALUES(?,?,?,?,?,?)',
                        (row['id'], row['version'], encode(row), actor.session, reason, now()))

    def create(self, actor, category, title, summary, content, kind='fact', sources=(), tags=()):
        if kind not in KINDS or not all(isinstance(x, str) and x.strip() for x in (category,title,summary,content)):
            raise ACBError('INVALID_ARGUMENT')
        with self.write():
            self._actor(actor)
            mid, ts = uid(), now()
            self.db.execute('''INSERT INTO memory(id,owner_id,project_id,group_id,category,title,summary,content,kind,sources_json,tags_json,version,created_by,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (mid,*actor.scope,category,title,summary,content,kind,encode(sources),encode(tags),1,actor.session,ts,ts))
            row = self._memory(actor, mid)
            self._record_version(row, actor, 'create')
            return row

    def read(self, actor, mid):
        return self._memory(actor, mid)

    def index(self, actor):
        self._actor(actor)
        rows = self.db.execute(f"SELECT category,COUNT(*) AS count FROM memory WHERE {SCOPE} AND status='active' GROUP BY category ORDER BY category", actor.scope)
        return [dict(r) for r in rows]

    def search(self, actor, query='', category=None, limit=20):
        self._actor(actor)
        if not isinstance(query, str) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ACBError('INVALID_ARGUMENT')
        # Literal substring search; not FTS or semantic search.
        sql = f"SELECT id,title,summary,version,kind,category FROM memory WHERE {SCOPE} AND status='active' AND (instr(title,?)>0 OR instr(summary,?)>0 OR instr(content,?)>0)"
        args = [*actor.scope,query,query,query]
        if category is not None:
            sql += ' AND category=?'
            args.append(category)
        sql += ' ORDER BY updated_at DESC,id LIMIT ?'
        return [dict(r) for r in self.db.execute(sql, (*args,limit))]

    def _change(self, actor, mid, expected_version, patch, reason, required_status=None):
        with self.write():
            row = self._memory(actor, mid, include_deleted=True)
            if row['user_locked']:
                raise ACBError('LOCKED')
            if row['version'] != expected_version:
                raise ACBError(f"VERSION_CONFLICT current_version={row['version']}")
            if required_status is not None and row['status'] != required_status:
                raise ACBError('INVALID_STATE')
            patch = dict(patch, version=expected_version+1, updated_at=now())
            # Keys come only from internal constants / update whitelist.
            fields = ','.join(f'{key}=?' for key in patch)
            result = self.db.execute(f'UPDATE memory SET {fields} WHERE id=? AND {SCOPE} AND version=?',
                                     (*patch.values(),mid,*actor.scope,expected_version))
            if result.rowcount != 1:
                raise ACBError('VERSION_CONFLICT')
            updated = self._memory(actor, mid, include_deleted=True)
            self._record_version(updated, actor, reason)
            return updated

    def update(self, actor, mid, expected_version, patch, reason):
        allowed = {'title','summary','content','category','kind'}
        if not patch or not patch.keys() <= allowed or not all(isinstance(v,str) and v.strip() for v in patch.values()):
            raise ACBError('INVALID_ARGUMENT')
        if 'kind' in patch and patch['kind'] not in KINDS:
            raise ACBError('INVALID_ARGUMENT')
        return self._change(actor, mid, expected_version, patch, reason, 'active')

    def delete(self, actor, mid, expected_version, reason):
        return self._change(actor, mid, expected_version, {'status':'deleted'}, reason, 'active')

    def restore(self, actor, mid, expected_version, reason):
        # Demo assumes trusted same-group actors have restore permission.
        return self._change(actor, mid, expected_version, {'status':'active'}, reason, 'deleted')

    def publish(self, actor, kind, payload, key, round_id=None):
        # Only ordinary participant event types; coordinator roles not implemented.
        if kind not in EVENTS or not key or not isinstance(payload, dict):
            raise ACBError('INVALID_ARGUMENT')
        with self.write():
            self._actor(actor)
            old = self.db.execute(f'SELECT * FROM public_event WHERE {SCOPE} AND actor=? AND idempotency_key=?', (*actor.scope,actor.session,key)).fetchone()
            if old:
                if (old['type'],old['payload_json'],old['round_id']) != (kind,encode(payload),round_id):
                    raise ACBError('IDEMPOTENCY_CONFLICT')
                return dict(old)
            seq = self.db.execute(f'SELECT COALESCE(MAX(seq),0)+1 FROM public_event WHERE {SCOPE}', actor.scope).fetchone()[0]
            eid = uid()
            self.db.execute('''INSERT INTO public_event(owner_id,project_id,group_id,seq,event_id,actor,type,payload_json,round_id,idempotency_key,created_at)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?)''', (*actor.scope,seq,eid,actor.session,kind,encode(payload),round_id,key,now()))
            return dict(self.db.execute('SELECT * FROM public_event WHERE event_id=?',(eid,)).fetchone())

    def events(self, actor, after=0, limit=100):
        self._actor(actor)
        if not isinstance(after,int) or after < 0 or not isinstance(limit,int) or not 1 <= limit <= 100:
            raise ACBError('INVALID_ARGUMENT')
        return [dict(r) for r in self.db.execute(f'SELECT * FROM public_event WHERE {SCOPE} AND seq>? ORDER BY seq LIMIT ?', (*actor.scope,after,limit))]

    def fork_create(self, actor, goal, snapshot, limits):
        # Metadata only: actual snapshot contents, tool grants and budgets are host responsibilities.
        with self.write():
            self._actor(actor)
            fid = uid()
            self.db.execute('INSERT INTO fork(id,parent_id,goal,snapshot_json,limits_json,status,created_at) VALUES(?,?,?,?,?,?,?)',
                            (fid,actor.session,goal,encode(snapshot),encode(limits),'queued',now()))
            return fid

    def _fork(self, actor, fid):
        self._actor(actor)
        row = self.db.execute('SELECT * FROM fork WHERE id=? AND parent_id=?',(fid,actor.session)).fetchone()
        if row is None:
            raise ACBError('NOT_FOUND')
        return dict(row)

    def fork_status(self, actor, fid):
        return self._fork(actor, fid)

    def fork_start(self, actor, fid):
        # Trusted executor callback (not an agent tool).
        with self.write():
            if self._fork(actor,fid)['status'] != 'queued':
                raise ACBError('INVALID_STATE')
            self.db.execute("UPDATE fork SET status='running' WHERE id=?",(fid,))

    def fork_finish(self, actor, fid, status, result):
        # Trusted executor calls only after completion or confirmed cancellation.
        with self.write():
            row = self._fork(actor,fid)
            valid = row['status'] == 'running' or (row['status'] == 'queued' and status == 'cancelled')
            if not valid or status not in TERMINAL:
                raise ACBError('INVALID_STATE')
            self.db.execute('UPDATE fork SET status=?,result_json=?,result_version=1 WHERE id=?',(status,encode(result),fid))

    def fork_close(self, actor, fid, acknowledged_result_version):
        with self.write():
            row = self._fork(actor,fid)
            if row['status'] not in TERMINAL or row['result_version'] != acknowledged_result_version:
                raise ACBError('INVALID_STATE')
            self.db.execute("UPDATE fork SET status='closed',closed_at=? WHERE id=?",(now(),fid))
