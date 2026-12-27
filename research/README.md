# Baseline research

The frozen [two-engine pilot](../pilot/README.md) and its [captures](../results/) remain at their original paths so existing reproduction instructions and citations work. The product build never reads either directory. The four local reference clones are optional, ignored by Git and absent from the APK. For the evidence behind the source selection see [REVIEW.md](../REVIEW.md).

## Android runtime experiments

The [NDK experiments](ndk-perf/README.md) include a separately buildable guest library, patches for other Android projects and the original phone and VM benchmark scripts. For the optimizations integrated into Hyperbionic, see the [engine](../docs/engine.md) and [Pixel results](../results/pixel-20261227.md).
