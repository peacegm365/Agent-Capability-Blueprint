"""No model calls; illustrates storage/lifecycle only."""
from tempfile import TemporaryDirectory
from pathlib import Path
from acb import Actor, Store, ACBError

with TemporaryDirectory() as tmp:
    path = Path(tmp)/'demo.db'
    a = Actor('local','example','ui','session-a')
    b = Actor('local','example','ui','session-b')
    store = Store(path)
    for actor in (a,b):
        store.register_session(actor)
    mem = store.create(a,'architecture/ui','组件约束','统一组件接口','先定义接口，再迁移调用者','constraint')
    print('A writes:',mem['id'])
    print('B index:',store.index(b))
    print('B recall:',store.read(b,mem['id'])['content'])
    store.update(b,mem['id'],1,{'content':'先定义接口与兼容层，再迁移调用者'},'确认新约束')
    try:
        store.update(a,mem['id'],1,{'content':'过期写入'},'演示冲突')
    except ACBError as e:
        print('Expected conflict:',e)
    store.publish(a,'analysis.published',{'summary':'接口需要兼容层'},'analysis-1')
    print('B public events:',store.events(b))
    f = store.fork_create(a,'检查调用者',{'public_seq':1},{'max_tokens':1000})
    store.fork_start(a,f)
    store.fork_finish(a,f,'succeeded',{'summary':'模拟执行结果（未调用模型）'})
    print('Parent collects:',store.fork_status(a,f)['result_json'])
    store.fork_close(a,f,1)
    print('Fork:',store.fork_status(a,f)['status'])
    store.close()
    store = Store(path)
    print('After restart:',store.read(b,mem['id'])['content'])
    store.close()
