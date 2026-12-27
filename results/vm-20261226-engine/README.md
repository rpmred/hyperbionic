# Engine against no engine, in a Linux VM

`samples.json` has every sample behind the [table](../../docs/performance.md#is-it-under-10), in the order taken. `pairs.py` is the script that took them, with the exact command of each job in `JOBS`.

- Ubuntu guest, Linux 6.8, arm64, six cores, on an Apple laptop. Each series was pinned to one core, and up to three ran at a time.
- The control is `chroot` into the same Debian 13 tree. Odd and even pairs swap the order.
- The clock covers the whole command, including the engine's own start. Unpacking the sources is outside it.
- The engine's link store existed and held about 22,000 objects, as after much use on a phone.
- The Debian tree is not the app's image. It has Debian's own GCC, CMake, Git, Python and Go 1.24. The app's image was checked for correct results only.
- An earlier build of the engine, measured the same evening, took 10.5% longer for `configure` at the median and 12.8% at p95. It asked the kernel about every opened file once the link store existed. That was fixed before these samples.
