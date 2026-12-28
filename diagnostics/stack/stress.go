// Exercise file semantics while the runtime schedules and interrupts threads.
package main

import (
	"errors"
	"fmt"
	"os"
	"os/signal"
	"runtime"
	"sync"
	"syscall"
	"time"
)

func must(err error) {
	if err != nil {
		panic(err)
	}
}

func check(ok bool) {
	if !ok {
		panic("filesystem mismatch")
	}
}

func main() {
	dir, err := os.MkdirTemp(".", "stress-")
	must(err)
	defer os.RemoveAll(dir)
	a, b := dir+"/a", dir+"/b"
	must(os.WriteFile(a, []byte("first"), 0600))
	must(os.Link(a, b))
	old, err := os.Open(a)
	must(err)
	defer old.Close()
	inspect := func(n uint64) {
		st, err := old.Stat()
		must(err)
		sys := st.Sys().(*syscall.Stat_t)
		check(st.Size() == 5 && uint64(sys.Nlink) == n && sys.Uid == 0 && sys.Gid == 0)
	}
	inspect(2)
	must(os.WriteFile(dir+"/next", []byte("replacement"), 0600))
	must(os.Rename(dir+"/next", a))
	inspect(1)
	must(os.Remove(b))
	must(os.Symlink("a", b))
	st, err := os.Lstat(b)
	must(err)
	check(st.Mode()&os.ModeSymlink != 0)
	_, err = os.Stat(a + "/missing")
	check(errors.Is(err, syscall.ENOTDIR))
	_, err = os.Stat(dir + "/missing")
	check(errors.Is(err, syscall.ENOENT))
	for i := 0; i < 128; i++ {
		fd, err := syscall.Open(a, syscall.O_RDONLY, 0)
		must(err)
		var s syscall.Stat_t
		must(syscall.Fstat(fd, &s))
		check(s.Size == 11)
		must(syscall.Close(fd))
		check(syscall.Fstat(fd, &s) == syscall.EBADF)
	}

	events := make(chan os.Signal, 1)
	signal.Notify(events, syscall.SIGUSR1)
	defer signal.Stop(events)
	var group sync.WaitGroup
	for i := 0; i < 16; i++ {
		group.Add(1)
		go func() {
			defer group.Done()
			for j := 0; j < 128; j++ {
				data, err := os.ReadFile(b)
				must(err)
				check(string(data) == "replacement")
				if j%16 == 0 {
					runtime.Gosched()
				}
			}
		}()
	}
	for i := 0; i < 8; i++ {
		must(syscall.Kill(os.Getpid(), syscall.SIGUSR1))
		select {
		case <-events:
		case <-time.After(5 * time.Second):
			panic("lost signal")
		}
		runtime.GC()
	}
	group.Wait()

	// A blocking FIFO open needs the original signal context for handoff.
	fifo := dir + "/fifo"
	must(syscall.Mkfifo(fifo, 0600))
	done := make(chan bool)
	go func() {
		must(os.WriteFile(fifo, []byte("fifo"), 0600))
		done <- true
	}()
	data, err := os.ReadFile(fifo)
	must(err)
	check(string(data) == "fifo" && <-done)
	fmt.Println("links rename errors reuse signals=8 reads=2048 fifo=ok")
}
