set -eu
cd /work
case "$1" in
pure) CGO_ENABLED=0 /opt/go/bin/go build -p 2 -o pure tests/pure.go && exec ./pure ;;
cgo) CGO_ENABLED=1 /opt/go/bin/go build -p 2 -o cgo tests/cgo.go && exec ./cgo ;;
*) exit 2 ;;
esac
