#include "sqlite3ext.h"
SQLITE_EXTENSION_INIT1
static void add(sqlite3_context *ctx, int n, sqlite3_value **v) {
    sqlite3_result_int(ctx, sqlite3_value_int(v[0])+40);
}
int sqlite3_extension_init(sqlite3 *db, char **error, const sqlite3_api_routines *api) {
    SQLITE_EXTENSION_INIT2(api);
    return sqlite3_create_function(db,"addforty",1,SQLITE_UTF8,0,add,0,0);
}
