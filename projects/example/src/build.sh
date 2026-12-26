set -eu
cd /work/projects/example
gcc -O2 main.c -o result
exec ./result
