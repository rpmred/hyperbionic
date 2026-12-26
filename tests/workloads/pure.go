package main

import (
	"fmt"
	"os"
	"os/exec"
	"runtime"
	"sync"
)

func main() {
	if len(os.Args) > 1 {
		fmt.Print("42")
		return
	}
	if runtime.Version() != "go1.27.5" {
		panic(runtime.Version())
	}
	var g sync.WaitGroup
	for i := 0; i < 8; i++ {
		g.Add(1)
		go func() {
			defer g.Done()
			for j := 0; j < 128; j++ {
				data, e := os.ReadFile("/etc/fixture")
				if e != nil || string(data) != "hyperbionic\n" {
					panic("read failed")
				}
			}
		}()
	}
	g.Wait()
	path, err := os.Executable()
	if err != nil {
		panic(err)
	}
	out, err := exec.Command(path, "child").Output()
	if err != nil || string(out) != "42" {
		panic("self exec failed")
	}
	fmt.Println("go=1.27.5 reads=1024 child=42")
}
