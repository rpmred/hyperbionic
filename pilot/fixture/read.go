// A static upstream Go runtime and concurrent independent file readers.
package main

import (
	"fmt"
	"os"
	"sync"
)

func main() {
	var group sync.WaitGroup
	for i := 0; i < 8; i++ {
		group.Add(1)
		go func() {
			defer group.Done()
			for j := 0; j < 128; j++ {
				data, err := os.ReadFile("/etc/fixture")
				if err != nil || string(data) != "hyperbionic\n" {
					panic("read failed")
				}
			}
		}()
	}
	group.Wait()
	fmt.Println("reads=1024")
}
