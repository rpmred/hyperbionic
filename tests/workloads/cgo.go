package main

/*
#cgo LDFLAGS: -lsqlite3
#include <sqlite3.h>
static int query(void) {
    sqlite3 *db;
    sqlite3_stmt *stmt;
    if (sqlite3_open("/work/go.db",&db) || sqlite3_exec(db,
        "BEGIN;CREATE TABLE IF NOT EXISTS t(n);DELETE FROM t;INSERT INTO t VALUES(42);COMMIT;",
        0,0,0)) return -1;
    sqlite3_close(db);
    if (sqlite3_open("/work/go.db",&db) || sqlite3_prepare_v2(db,"SELECT n FROM t",-1,&stmt,0)
        || sqlite3_step(stmt)!=SQLITE_ROW) return -2;
    int x=sqlite3_column_int(stmt,0);
    sqlite3_finalize(stmt);
    sqlite3_close(db);
    return x;
}
*/
import "C"
import "fmt"

func main() {
	if C.query() != 42 {
		panic("SQLite transaction failed")
	}
	fmt.Println("cgo sqlite=42")
}
