cd ~/src
( bash build_linux.sh $HOME/src/before $HOME/b/before >~/b_before.log 2>&1; tail -2 ~/b_before.log ) &
cd ~/b/fast; time timeout 400 ./tests > ~/fast.log 2>&1; echo "fast exit $?"; wait
cd ~/b/before; time timeout 400 ./tests > ~/before.log 2>&1; echo "before exit $?"
tail -5 ~/fast.log; echo ----; tail -5 ~/before.log
