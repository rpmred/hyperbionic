#include <node_api.h>
static napi_value init(napi_env env, napi_value exports) {
    napi_value value;
    return napi_create_int32(env,2,&value)==napi_ok ? value : NULL;
}
NAPI_MODULE(hb, init)
