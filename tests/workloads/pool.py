import multiprocessing as mp
from multiprocessing.shared_memory import SharedMemory
import sqlite3
import sys

def compute(job):
    name, i = job
    shared = SharedMemory(name=name)
    try:
        shared.buf[i] = i+1
        return i+1
    finally:
        shared.close()

if __name__ == "__main__":
    assert sys.version_info[:3] == (3,15,3)
    with sqlite3.connect("/work/test.db") as db:
        db.execute("create table if not exists t(n)")
        db.execute("delete from t")
        db.execute("insert into t values(42)")
    db.close()
    with sqlite3.connect("/work/test.db") as db:
        assert db.execute("select n from t").fetchone() == (42,)
    db.close()
    segment = SharedMemory(create=True, size=8)
    try:
        with mp.get_context("spawn").Pool(2) as pool:
            assert sum(pool.map(compute, [(segment.name, i) for i in range(8)])) == 36
            assert list(segment.buf) == list(range(1,9))
    finally:
        segment.close()
        segment.unlink()
    print("python=3.15.3 sqlite=42 pool=36 shm=ok")
