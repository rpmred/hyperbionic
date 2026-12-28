set -eu
export PATH=/usr/bin:/bin
cd /work/projects/node-source/node-v26.15.1/out/Release
g++ --version | head -1
cmd=$(ninja -t commands obj/deps/ada/ada.ada.o | tail -1)
echo "$cmd"
for opt in O1 O2; do
  echo "isolated $opt"
  args=$(printf '%s\n' "$cmd" | sed "s@obj/deps/ada/ada.ada.o@/tmp/ada-check-$opt.o@g;s/ -O1 / -$opt /")
  if $args >/tmp/hb-ada-$opt.log 2>&1; then
    ls -l /tmp/ada-check-$opt.o
  else
    grep 'error:' /tmp/hb-ada-$opt.log |head -2
  fi
done
