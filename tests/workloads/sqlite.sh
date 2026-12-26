set -eu
cd /work/sqlite
case "$1" in
clean)
    gcc -O0 -c sqlite3.c -o sqlite3.o
    gcc -O0 -c shell.c -o shell.o
    gcc shell.o sqlite3.o -lm -ldl -lpthread -o dbshell
    gcc -shared -fPIC -I. /work/tests/extension.c -o addforty.so
    ./dbshell research.db 'BEGIN; CREATE TABLE IF NOT EXISTS t(x); DELETE FROM t; INSERT INTO t VALUES(2); COMMIT;'
    ;;
incremental)
    gcc -O0 -c shell.c -o shell.o
    gcc shell.o sqlite3.o -lm -ldl -lpthread -o dbshell
    ;;
reopen) ;;
*) exit 2 ;;
esac
./dbshell research.db '.load ./addforty' 'select sqlite_version(),addforty(x) from t'
