set -eu
cd /work
case "$1" in
std)
    packages=$(CGO_ENABLED=0 /opt/go/bin/go list std)
    for name in go/doc go/doc/comment net/http runtime; do
        printf '%s\n' "$packages" | grep -Fxq "$name"
    done
    echo 'go std=ok'
    ;;
pure) CGO_ENABLED=0 /opt/go/bin/go build -p 2 -o pure tests/pure.go && exec ./pure ;;
cgo) CGO_ENABLED=1 /opt/go/bin/go build -p 2 -o cgo tests/cgo.go && exec ./cgo ;;
*) exit 2 ;;
esac
