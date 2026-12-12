import sqlite3, multiprocessing as mp, tempfile, os, time, sys
def connect(path):
    return sqlite3.connect(path,timeout=20,isolation_level=None)
claim="""UPDATE jobs SET owner=?, gen=gen+1, deadline=110
 WHERE id=? AND done=0 AND (owner IS NULL OR deadline<=100)"""
finish="""UPDATE jobs SET done=1 WHERE id=? AND owner=? AND gen=? AND deadline>? AND done=0"""
def worker(path,n,jid,barrier,q,naive):
    db=connect(path)
    if naive:
        assert db.execute("SELECT owner FROM jobs WHERE id=?",(jid,)).fetchone()==(None,)
    barrier.wait(20)
    if naive:
        k=db.execute("UPDATE jobs SET owner=? WHERE id=?",(n,jid)).rowcount
    else:
        k=db.execute(claim,(n,jid)).rowcount
    q.put(k)
    db.close()
def test(path,clients,slots,naive):
    db=connect(path)
    db.execute('DELETE FROM jobs')
    db.executemany('INSERT INTO jobs VALUES(?,NULL,0,0,0)',[(i,) for i in range(slots)])
    db.close()
    b=mp.Barrier(clients);q=mp.Queue()
    ps=[mp.Process(target=worker,args=(path,i,i%slots,b,q,naive)) for i in range(clients)]
    for p in ps:p.start()
    for p in ps:p.join(30);assert p.exitcode==0
    wins=sum(q.get(timeout=2) for p in ps)
    assert wins==(clients if naive else slots)
    return wins
if __name__=='__main__':
    mp.set_start_method("fork")
    print(sys.version.split()[0],sqlite3.sqlite_version)
    with tempfile.TemporaryDirectory() as d:
        path=os.path.join(d,'job.db')
        db=connect(path);db.execute('pragma journal_mode=wal')
        db.execute('CREATE TABLE jobs(id INTEGER PRIMARY KEY,owner INT,gen INT,deadline INT,done INT)')
        db.close()
        for n in [2,4,8,16]:
            for slots,naive in [(1,True),(1,False),(2,False)]:
                counts=[test(path,n,slots,naive) for _ in range(10)]
                print(n,slots,'split' if naive else 'atomic',counts,flush=True)
        db=connect(path)
        old,gen=db.execute("SELECT owner,gen FROM jobs WHERE id=0").fetchone()
        assert db.execute(finish,(0,old,gen,110)).rowcount==0
        assert db.execute("UPDATE jobs SET owner=50,gen=gen+1,deadline=120 WHERE id=0 AND deadline<=110 AND done=0").rowcount==1
        assert db.execute(finish,(0,old,gen,111)).rowcount==0
        assert db.execute(finish,(0,50,gen+1,111)).rowcount==1
        assert db.execute(finish,(0,50,gen+1,111)).rowcount==0
        db.execute("INSERT INTO jobs VALUES(7,50,3,120,0)")
        assert db.execute(finish,(7,50,2,111)).rowcount==0
        assert db.execute(finish,(7,50,3,111)).rowcount==1
        print('PASS expiry, reassign, late result, double finish, same owner old generation')

