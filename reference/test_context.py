import unittest
from dataclasses import replace
from context import Segment, Task, plan_view, ArtifactCache, memory_block
from acb import Store, Actor

class TestContext(unittest.TestCase):
    def test_active_original_and_finished_cleanup(self):
        segments=[Segment('source','exact code',('a',),retention='working_set'),
                  Segment('junk','duplicate log',retention='disposable'),
                  Segment('unknown','not classified'), Segment('root','index',pinned=True)]
        plan=plan_view(segments,[Task('a')])
        self.assertEqual(plan['dropped'],('junk',))
        self.assertEqual(plan['kept'][0].text,'exact code')
        done=Task('a','completed',True,True)
        self.assertEqual(plan_view(segments,[done])['dropped'],('source','junk'))
        for bad in [replace(done,verified=False),replace(done,checkpoint_saved=False),replace(done,pending_tools=1),replace(done,pending_forks=1)]:
            self.assertNotIn('source',plan_view(segments,[bad])['dropped'])

    def test_shared_dependencies_and_tool_group(self):
        segments=[Segment('shared','code',('a','b'),retention='working_set'),
                  Segment('old','dependency',('a',),retention='working_set'),
                  Segment('current','edit',('b',),('old',),retention='working_set',atomic_group='tool'),
                  Segment('result','tool data',retention='disposable',atomic_group='tool')]
        done=Task('a','completed',True,True)
        self.assertEqual(plan_view(segments,[done,Task('b')])['dropped'],())
        self.assertEqual(plan_view(segments,[done,replace(done,id='b')])['dropped'],('shared','old','current','result'))

    def test_modes_and_unknown_tasks(self):
        segments=[Segment('cold','historical',retention='cold'),Segment('missing','file',('missing',),retention='working_set')]
        self.assertEqual(plan_view(segments,[])['summary_candidates'],())
        for mode in ['normal','extreme']:
            result=plan_view(segments,[],mode)
            self.assertEqual(result['summary_candidates'],('cold',))
            self.assertEqual(result['summary_mode'],mode)
            self.assertEqual(result['dropped'],())
        with self.assertRaises(ValueError): plan_view(segments,[],'invalid')

    def test_cache_reuses_exact_version_only(self):
        c=ArtifactCache(); scope=('u','p','g')
        h=c.put(scope,'src.py','v1',(1,3),'exact')
        self.assertEqual(c.get(scope,'src.py','v1',(1,3),True),('exact',h))
        for args in [(scope,'src.py','v2',(1,3),True),(scope,'src.py','v1',(1,4),True),(scope,'src.py','v1',(1,3),False),(('u','p','other'),'src.py','v1',(1,3),True),(scope,'src.py',None,(1,3),True)]:
            self.assertIsNone(c.get(*args))

    def test_memory_recall_after_twenty_view_rebuilds(self):
        s=Store(':memory:')
        try:
            a=Actor('u','p','g','a'); b=Actor('u','p','other','b')
            s.register_session(a); s.register_session(b)
            m=s.create(a,'workflow/build','Build workflow','Verified build script','./编译.sh','experience')
            for i in range(20):
                plan_view([Segment(str(i),'old log',retention='disposable')],[])
                self.assertEqual(memory_block(s,a)['index'][0]['category'],'workflow/build')
            self.assertEqual(memory_block(s,a,'build')['records'][0]['content'],'./编译.sh')
            self.assertEqual(memory_block(s,b,'build')['records'],[])
            s.delete(a,m['id'],1,'obsolete')
            self.assertEqual(memory_block(s,a,'build')['records'],[])
        finally: s.close()
