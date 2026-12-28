```text


                 _________    \
            /   /         \    \
           /   /    __\__  \    \____             ______ _______  ____
          /   /   \ \    \  \               /\
         /   /      /    /   \_________/\  /  \  _________________     \
        /   /      /    /                \/    \/                 \     \
       /   /      /    /\______   _ ___/\\____ ___/\\____ ___/\\___\     \
          /      /      \\_    / / \\_        \\_        \\_      \ \     \
     /   /     /          /   / /    /          /    __    /      / /\       'execve
    /   /     /    __    /   / /    /    __    /    __/   /    __/ / /      'openat2
   /   /     /      //  /   /      /      //  /   _____  /    /     /      'faccessat2
  /   /     /      //  /          /    _ /   /   ____   /    /     /      'linkat
 /   /     /      //  /          /          /        \ /    /     /      'io_uring
/   /    _/      /  _/          /         _/         _/    /     /      'shmget
\  /     \  __   \_ \  ____    /    _____ \  _______ \  __ \    /
   \      \/    \/   \/ ___   /      /     \/\_____   \/       /    ______ _____
    \                  /     /      /                         /                 \
   \ \           |     \____ \_____/        |                /                   \
    \ \          |                          |               /_____________
     \ \         :                          :                             \
      \ \        .          __\__     ____  .                      ____    \        \
         \                \ \    \  /    /                       /    /     \        \
        \ \                 /    /  \___/                        \___/       \        \
         \ \__________     /    /                                             \        \
          \          /    /    /\______ ___/\\____ ___/\\____ ______ ____/\\___\
           \____    /    /      \\_    \\_        \\_        \\_    \\_        \\\       \
                   /   /          /      /          /          /      /    ____/ \       /
                  /   /    __    /      /    __    /    __    /      /    /    _//      /
                 /   /      //  /      /      //  /      //  /      /    /      /      /
                /   /    _ /   /      /    _ /   /      //  /      /    /__    /      /
               /   /          /      /          /      //  /      /         / //     /
              /  _/         _/     _/         _/      /  _/     _/         / //     /
              \  \  _______ \  ___ \  _______ \  __   \_ \  ___ \  ________ //     /
               \  \/\_____   \/\_   \/\_____   \/    \/   \/\_   \/\______ /
                \__________________/\__________________/\_________________/      /
                  ____ ____  _______ ________ ____  _______ ________ ____  _____/
                          |                    |                      :
                          :                    |                      .
                          .                    :
                                               .


                                a n d r o i d   r u n t i m e

                                linux syscalls. run anything.

            stock arm64 // no root // no vm // no emulator // 8% overhead or bust
```

[Build and run](docs/implementation.md) · [Pixel results and limits](docs/qualification.md) · [Performance investigation](docs/performance.md) · [Engineering plan](SOLUTION.md) · [121-issue map](COVERAGE.md)

[Linux engine speedups](SPEEDUPS.md) · [Guest runtime, patches and benchmarks](research/ndk-perf/README.md)

[Node TCP and Codex on Xiaomi](results/xiaomi-node-codex-20261228/README.md) · [Developer workbench](experiments/README.md) · [Detached jobs](experiments/detached/README.md)

[Next steps and performance budgets](docs/next-steps.md) · [Xiaomi tests](results/xiaomi-20261228/README.md) · [Two-CPU Linux reference](results/linux-arm64-20261228/README.md)
