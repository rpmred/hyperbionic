# Ordinary projects, each made and built from nothing with the tools people use.
set -eu
kind=$1
dir=/work/tools-$kind
rm -rf "$dir"
mkdir -p "$dir/src"
cd "$dir"
exec 3>&1 >log 2>&1
trap 'test $? = 0 || tail -c 1200 log >&3' EXIT

cat > src/answer.h <<'C'
#ifdef __cplusplus
extern "C"
#endif
int answer(int);
C
cat > src/answer.c <<'C'
#include "answer.h"
int answer(int n) { return 2 * n; }
C
cat > src/main.cc <<'C'
#include <iostream>
#include <map>
#include <regex>
#include <string>
#include <thread>
#include "answer.h"
int main(int argc, char **argv) {
  std::map<std::string, int> values;
  std::thread([&] { values["answer"] = answer(21); }).join();
  if (!std::regex_match(std::string("answer"), std::regex("a.*r"))) return 1;
  std::cout << (argc > 1 ? argv[1] : "main") << "=" << values["answer"] << std::endl;
}
C

case $kind in
autotools)
  cd src
  cat > configure.ac <<'C'
AC_INIT([demo], [1.0])
AC_CONFIG_AUX_DIR([aux])
AC_CONFIG_MACRO_DIRS([m4])
AM_INIT_AUTOMAKE([foreign subdir-objects])
AC_PROG_CC
AC_PROG_CXX
AM_PROG_AR
LT_INIT
AC_CHECK_HEADERS([stdlib.h unistd.h pthread.h sys/mman.h])
AC_CHECK_FUNCS([fork mmap memfd_create])
AC_SEARCH_LIBS([pthread_create], [pthread])
AC_CONFIG_FILES([Makefile])
AC_OUTPUT
C
  cat > Makefile.am <<'C'
ACLOCAL_AMFLAGS = -I m4
lib_LTLIBRARIES = libanswer.la
libanswer_la_SOURCES = answer.c answer.h
bin_PROGRAMS = demo
demo_SOURCES = main.cc
demo_LDADD = libanswer.la
TESTS = check.sh
EXTRA_DIST = check.sh
C
  printf '#!/bin/sh\ntest "$(./demo check)" = check=42\n' > check.sh
  chmod +x check.sh
  mkdir m4
  autoreconf --install
  mkdir ../out
  cd ../out
  ../src/configure --prefix="$dir/installed"
  make -j4
  make check
  make install
  make dist
  tar -tzf demo-1.0.tar.gz | grep -q demo-1.0/configure
  "$dir/installed/bin/demo" autotools >&3
  ;;
cmake)
  cat > src/CMakeLists.txt <<'C'
cmake_minimum_required(VERSION 3.25)
project(demo C CXX)
set(CMAKE_CXX_STANDARD 20)
find_package(Threads REQUIRED)
add_library(answer SHARED answer.c)
add_executable(demo main.cc)
target_link_libraries(demo answer Threads::Threads)
enable_testing()
add_test(NAME check COMMAND demo check)
install(TARGETS demo answer)
C
  cmake -S src -B out -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_RPATH='$ORIGIN/../lib'
  cmake --build out
  ctest --test-dir out
  cmake --install out --prefix "$dir/installed"
  touch src/answer.c
  ninja -C out > again
  grep answer.c.o again
  ninja -C out > again
  grep 'no work to do' again
  cmake -S src -B out2 -G 'Unix Makefiles'
  make -C out2 -j4
  "$dir/installed/bin/demo" cmake >&3
  ;;
meson)
  cat > src/meson.build <<'C'
project('demo', 'c', 'cpp', default_options: ['cpp_std=c++20'])
lib = shared_library('answer', 'answer.c')
exe = executable('demo', 'main.cc', link_with: lib, dependencies: dependency('threads'))
test('check', exe)
C
  meson setup out src
  meson compile -C out
  meson test -C out
  out/demo meson >&3
  ;;
git)
  export GIT_AUTHOR_NAME=demo GIT_AUTHOR_EMAIL=demo@example.invalid
  export GIT_COMMITTER_NAME=demo GIT_COMMITTER_EMAIL=demo@example.invalid
  cd src
  test "$(git config --system core.createObject)" = rename
  git init -q -b main .
  git add .
  git commit -qm first
  git checkout -qb change
  sed -i 's/2 \* n/n + n/' answer.c
  git diff | patch -p1 -R
  sed -i 's/2 \* n/n + n/' answer.c
  git commit -qam second
  git checkout -q main
  git merge -q --no-edit change
  git tag v1
  cd ..
  git clone -q src copy
  git -C copy fsck --strict
  find copy -name '*.c' -print0 | xargs -0 grep -l 'n + n'
  make -C copy CC=gcc LDLIBS=-lstdc++ answer.o main.o
  g++ copy/answer.o copy/main.o -o demo
  ./demo "git-$(git -C copy log --oneline | wc -l | tr -d ' ')" >&3
  ;;
esac
