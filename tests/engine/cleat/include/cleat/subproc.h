#pragma once
#include <stdio.h>
#include <stc/cstr.h>
extern FILE *stdout_, *stderr_;
typedef struct { VecStr vec_cmd; cstr *stdout_, *stderr_; int *exit_code; } SubprocArgs;
#undef stdout
#undef stderr
#define stdout stdout_
#define stderr stderr_
typedef int FailableResult;
FailableResult run_subproc(SubprocArgs);
static inline void failable_result_drop(FailableResult *r) { (void)r; }
