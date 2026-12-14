import tempfile
import unittest
from pathlib import Path
from acb import Actor, Store, ACBError


class TestACB(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)/'memory.db'
        self.s = Store(self.path)
        self.a = Actor('u','p','g','a')
        self.b = Actor('u','p','g','b')
        self.c = Actor('u','p','other','c')
        self.d = Actor('u2','p','g','d')
        for actor in (self.a,self.b,self.c,self.d):
            self.s.register_session(actor)

    def tearDown(self):
        self.s.close()
        self.tmp.cleanup()

    def memory(self):
        return self.s.create(self.a,'架构/UI','界面规范','使用组件库','完整规范','constraint')

    def test_persistence_and_scope(self):
        m = self.memory()
        self.s.close()
        self.s = Store(self.path)
        self.assertEqual(self.s.read(self.b,m['id'])['content'],'完整规范')
        self.assertEqual(self.s.index(self.b),[{'category':'架构/UI','count':1}])
        self.assertEqual(len(self.s.search(self.b,'界面')),1)
        for actor in (self.c,self.d):
            self.assertEqual(self.s.index(actor),[])
            self.assertEqual(self.s.search(actor,'界面'),[])
            with self.assertRaisesRegex(ACBError,'NOT_FOUND'):
                self.s.read(actor,m['id'])

    def test_cas_and_history(self):
        m = self.memory()
        s2 = Store(self.path)
        try:
            self.s.update(self.a,m['id'],1,{'content':'新规范'},'用户确认')
            with self.assertRaisesRegex(ACBError,'VERSION_CONFLICT'):
                s2.update(self.b,m['id'],1,{'content':'旧基线修改'},'冲突')
            self.assertEqual(s2.read(self.b,m['id'])['version'],2)
            self.assertEqual(s2.db.execute('SELECT COUNT(*) FROM memory_version').fetchone()[0],2)
        finally:
            s2.close()

    def test_soft_delete_restore(self):
        m = self.memory()
        self.s.delete(self.b,m['id'],1,'重复')
        self.assertEqual(self.s.search(self.a,'界面'),[])
        with self.assertRaisesRegex(ACBError,'NOT_FOUND'):
            self.s.read(self.a,m['id'])
        self.assertEqual(self.s.restore(self.a,m['id'],2,'恢复')['version'],3)

    def test_user_lock(self):
        m = self.memory()
        self.s.db.execute('UPDATE memory SET user_locked=1 WHERE id=?',(m['id'],))
        with self.assertRaisesRegex(ACBError,'LOCKED'):
            self.s.delete(self.a,m['id'],1,'删除')

    def test_events_idempotent_and_scoped(self):
        e = self.s.publish(self.a,'analysis.published',{'result':'x'},'k1')
        self.assertEqual(self.s.publish(self.a,'analysis.published',{'result':'x'},'k1')['event_id'],e['event_id'])
        with self.assertRaisesRegex(ACBError,'IDEMPOTENCY_CONFLICT'):
            self.s.publish(self.a,'analysis.published',{'result':'y'},'k1')
        self.s.publish(self.b,'task.completed',{},'k2')
        self.assertEqual([r['seq'] for r in self.s.events(self.a)],[1,2])
        self.assertEqual([r['seq'] for r in self.s.events(self.b,after=1)],[2])
        self.assertEqual(self.s.events(self.c),[])
        self.assertEqual(self.s.events(self.d),[])

    def test_fork_parent_and_lifecycle(self):
        f = self.s.fork_create(self.a,'检查接口',{'public_seq':0},{'tokens':1000})
        with self.assertRaisesRegex(ACBError,'NOT_FOUND'):
            self.s.fork_status(self.b,f)
        with self.assertRaisesRegex(ACBError,'INVALID_STATE'):
            self.s.fork_close(self.a,f,0)
        self.s.fork_start(self.a,f)
        self.s.fork_finish(self.a,f,'succeeded',{'summary':'通过'})
        with self.assertRaisesRegex(ACBError,'INVALID_STATE'):
            self.s.fork_close(self.a,f,0)
        self.s.fork_close(self.a,f,1)
        self.assertEqual(self.s.fork_status(self.a,f)['status'],'closed')

    def test_fork_cancel_before_start(self):
        f = self.s.fork_create(self.a,'取消示例',{}, {})
        self.s.fork_finish(self.a,f,'cancelled',{'summary':'执行前取消'})
        self.s.fork_close(self.a,f,1)
        self.assertEqual(self.s.fork_status(self.a,f)['status'],'closed')

    def test_forged_scope_rejected(self):
        fake = Actor('u','p','other','a')
        with self.assertRaisesRegex(ACBError,'FORBIDDEN'):
            self.s.index(fake)


if __name__ == '__main__':
    unittest.main()
