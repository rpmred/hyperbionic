#!/system/bin/sh
# time.sh <rounds> <"variants"> <"workloads">: prints start and end in nanoseconds.
# A variant is an engine, with @mask for fixed cores, with +VARIABLE to set one.
R=/data/local/tmp/gr-droidnative; cd $R
i=0; while [ $i -lt $1 ]; do for w in $3; do for v in $2; do
  p=${v%%[@+]*}; m=7f; e=UNUSED; case $v in *@*) m=${v#*@};; *+*) e=${v#*+};; esac
  a=$(date +%s%N); o=$(eval "export $e=1"; taskset $m ./run.sh $p /bin/sh /root/work.sh $w 2>&1 | tr '\n' ' '); b=$(date +%s%N)
  echo "$w $v $a $b $o"
done; done; i=$((i+1)); done
