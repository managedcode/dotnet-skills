---
name: blazing-fast-dotnet
description: High-performance .NET guidance for writing and tuning C# apps and benchmarks (BenchmarkDotNet, ASP.NET, challenges). Use when asked to make .NET code faster, reduce allocations or GC overhead, fix lock contention or thread pool starvation, inspect JIT codegen, profile apps, or tune runtime/NativeAOT settings.
---

# Blazing Fast .NET Performance

> [!WARNING]
> Much of the advice here might not age well: as .NET evolves, old hacks and custom knobs may become obsolete or even detrimental. Apply only after careful consideration and testing. Revisit periodically to ensure continued relevance.

This skill focuses on optimizing .NET applications for maximum performance, providing tips, techniques, and best practices to achieve blazing-fast execution times. It targets .NET 10.0 and 11.0. Older versions have not been tested.

**Contents**

- [Profiling and Performance Analysis](#profiling-and-performance-analysis)
  - [dotnet-counters](#dotnet-counters)
  - [dotnet-trace](#dotnet-trace)
  - [Low-level profiling with Linux `perf`](#low-level-profiling-with-linux-perf)
  - [Popular low-level problems](#popular-low-level-problems)
  - [Inspecting JIT codegen](#inspecting-jit-codegen)
- [Best practices for high-performance C# code](#best-practices-for-high-performance-c-code)
  - [Quick tips](#quick-tips)
  - [Strings and globalization](#strings-and-globalization)
  - [Thread pool starvation](#thread-pool-starvation)
  - [Async and runtime-async](#async-and-runtime-async)
  - [Contention on shared state](#contention-on-shared-state)
    - [False sharing](#false-sharing)
  - [Helping the JIT optimize](#helping-the-jit-optimize)
  - [Safe vectorization (SIMD or SWAR)](#safe-vectorization-simd-or-swar)
    - [Span.Slice and range syntax](#spanslice-and-range-syntax)
  - [Generic specialization via static abstract members](#generic-specialization-via-static-abstract-members)
- [ASP.NET Core](#aspnet-core)
  - [Hosting and logging](#hosting-and-logging)
  - [JSON and response writing](#json-and-response-writing)
  - [Routing and middleware](#routing-and-middleware)
  - [Kestrel socket transport](#kestrel-socket-transport)
  - [Beyond benchmarks](#beyond-benchmarks)
- [Magic knobs to Tune .NET Performance](#magic-knobs-to-tune-net-performance)
- [NativeAOT-specific tuning](#nativeaot-specific-tuning)
- [General notes](#general-notes)

# Profiling and Performance Analysis

Start cheap and go deeper only when needed: counters (what kind of bottleneck?) → traces (where?) → `perf` and JIT disassembly.
Install the tools with:

```sh
dotnet tool install -g dotnet-counters
dotnet tool install -g dotnet-trace
dotnet tool install -g dotnet-stack
dotnet tool install -g dotnet-symbol
```

## dotnet-counters

[dotnet-counters](https://learn.microsoft.com/dotnet/core/diagnostics/dotnet-counters) is a low-overhead, first-level triage tool. Run it while the app is under load:

```sh
dotnet-counters monitor -p <pid>                                    # System.Runtime counters by default
dotnet-counters monitor -p <pid> --counters System.Runtime,Microsoft.AspNetCore.Hosting,System.Net.Http
dotnet-counters collect -p <pid> --format csv -o counters.csv      # save for post-processing
```

See the `System.Runtime` [built-in metrics](https://learn.microsoft.com/dotnet/core/diagnostics/built-in-metrics-runtime) (.NET 9+) for what each counter means. Typical readings:

| Symptom | Counters | Next step |
| --- | --- | --- |
| Low CPU, rising latency | `dotnet.thread_pool.queue.length` grows, `dotnet.thread_pool.thread.count` keeps creeping up | [Thread pool starvation](#thread-pool-starvation) |
| Throughput doesn't scale with cores | `dotnet.monitor.lock_contentions` rate | `dotnet-trace --clrevents contention`, [Contention on shared state](#contention-on-shared-state) |
| High CPU, much of it in GC | `dotnet.gc.pause.time`, `dotnet.gc.collections` (gen2 share), `dotnet.gc.heap.total_allocated` rate | [Allocations and GC](#allocations-and-gc) |
| Unexplained slow requests | `dotnet.exceptions` rate | `dotnet-trace --clrevents exception` |
| Numbers still drifting | `dotnet.jit.compiled_methods` still growing | Not at steady state yet: warm up longer |

## dotnet-trace

[dotnet-trace](https://learn.microsoft.com/dotnet/core/diagnostics/dotnet-trace) collects EventPipe traces on any OS without root or a native profiler (managed frames only):

```sh
dotnet-trace collect -p <pid> --duration 00:00:00:10    # default profiles: dotnet-common + dotnet-sampled-thread-time
dotnet-trace collect -p <pid> --profile gc-verbose      # GCs + sampled allocations: which types/stacks allocate
dotnet-trace collect -p <pid> --clrevents contention    # lock contention events with stacks
dotnet-trace collect -p <pid> --providers Microsoft-Windows-DotNETRuntime:0x80000000000:4  # .NET 10+: randomized allocation sampling, cheaper than gc-verbose
dotnet-trace collect -- ./MyApp arg1                    # trace from startup
dotnet-trace list-profiles

dotnet-trace report trace.nettrace topN -n 20           # top methods (exclusive) as plain text
dotnet-trace report trace.nettrace topN -n 20 --inclusive
dotnet-trace convert trace.nettrace --format Speedscope # open in https://www.speedscope.app
```

On Linux with kernel 6.4+ and root, `dotnet-trace collect-linux` (.NET 10+) records native, kernel and managed frames in one trace without the `perf` setup below.

For more tips on using `dotnet-trace`, refer to the [dotnet-trace collection skill](https://raw.githubusercontent.com/dotnet/skills/refs/heads/main/plugins/dotnet-diag/skills/dotnet-trace-collect/SKILL.md).

## Low-level profiling with Linux `perf`

The instructions below are mostly for CoreCLR/JIT scenarios on Linux with the native `perf` tool. NativeAOT/R2R scenarios should presumably work as is, without `perf inject`.

Typically, the following environment variables need to be set in the context of the running application:

```sh
DOTNET_PerfMapEnabled=1
DOTNET_PerfMapStubGranularity=3
DOTNET_JitFramed=1
DOTNET_EnableWriteXorExecute=0
```

`DOTNET_PerfMapEnabled` has an overhead of its own: set it for the profiling run only, not for the runs you take throughput numbers from.

What to profile depends on the scenario. Typically it's steady-state performance, so wait until the process is properly warmed up (e.g. 1 minute), then attach and collect traces:

```sh
perf record -k 1 -g -F 3999 -p $PROCESS_PID -o perf.data -- sleep 5
```
Next, symbolize the collected JIT frames using `perf inject`:

```sh
perf inject --input perf.data --jit --output perfjit.data
```

Then use the resulting `perfjit.data` file as needed, e.g. to generate flame graphs or annotated asm:

```sh
# annotated asm & report:
perf report --input perfjit.data --no-children --percent-limit 1 --stdio > perf_report.txt
perf annotate --stdio2 -i perfjit.data --percent-limit 1 -M intel > perf.asm

# Generate flamegraph (svg)
git clone --depth 1 --quiet https://github.com/brendangregg/FlameGraph || true
perf script -i perfjit.data | ./FlameGraph/stackcollapse-perf.pl | ./FlameGraph/flamegraph.pl > flamegraph.svg
```

Now `perf.asm` contains the annotated assembly output for the hottest methods in your application. Keep in mind that sample attribution is imprecise ("skid"): the cost is often reported on an instruction shortly after the one that actually stalls (e.g. right after a slow load or division), so inspect the neighboring instructions too.

In case of missing symbols you may need to use `dotnet-symbol` to download the necessary debug symbols for .dll/.dylib/.so:

```sh
dotnet-symbol --symbols $PUBLISH_FOLDER/*.dll
dotnet-symbol --symbols $PUBLISH_FOLDER/*.so
```

All other `perf`-related techniques (e.g. c2c, branch profiling, cache misses) can be applied similarly, depending on the performance aspects you want to analyze.

For simple functions, create a self-contained console application that calls the function in an infinite loop. For BenchmarkDotNet, use the in-process toolchain (`-i` or `[InProcess]`) with a long iteration duration and a very large iteration count so it is clear which process to attach `perf` to.

## Popular low-level problems

- Cache contention and false sharing in multi-threaded code. Fix with per-thread data and padding (see [False sharing](#false-sharing)).
- Bounds checks not being elided by the JIT.
- Redundant computations that the JIT doesn't hoist out of loops or remove through common subexpression elimination (CSE).
- Store-to-load forwarding stalls, e.g. writing a struct field by field and reading it back with a wider load.
- Huge methods (giant `switch`, generated code, heavy inlining) running out of JIT-tracked locals (1024 by default, including JIT temps). Locals over the limit are untracked: they stay on the stack and miss most optimizations. Near the limit, the JIT also stops inlining (`too many locals` in inlining-failure events). Disasm shows lots of stack spills. Split the method, or try `DOTNET_JitMaxLocalsToTrack=0x10000` (see the knobs table).
- Register spills across calls in hot loops: even a rarely taken `[NoInlining]` call inside a loop caps live loop variables to x64's callee-saved registers (5 on Unix, 7 on Windows), spilling the rest to the stack every iteration.
- Bad data locality causing cache misses.
- Code alignment noise. Loop or branch placement, Intel JCC erratum - not something we can control, just to keep in mind when analyzing performance variations.
- GC's alignment is 8 bytes (64-bit), which might not be suitable for SIMD optimizations (e.g. AVX512 might penalize every load/store if misaligned since the cache line is 64 bytes).

## Inspecting JIT codegen

These are diagnostic switches (not tuning knobs) and work with the shipped Release runtime:

```sh
DOTNET_JitDisasm="Test"            # method list: 'Test', 'Program:Test', '*Test*', 'Program:*' (space-separated)
DOTNET_JitDisasmSummary=1          # list every jitted method with its tier
DOTNET_JitStdOutFile=/tmp/jit.txt  # write JIT output to a file instead of stdout
DOTNET_JitDisasmDiffable=1         # stable output (no addresses) for before/after diffs
DOTNET_JitDisasmOnlyOptimized=1    # show only Tier-1/FullOpts code
```
^ might require `MethodImplOptions.NoInlining` on the method to ensure it gets JIT-compiled and not inlined away.

> [!TIP]
> Set them only for the app process, not for `dotnet run`, which would also dump the SDK's own methods.

- A method is compiled several times as it tiers up. Judge the last version: header `; Tier1 code` (or `; Tier1-OSR code` / `; FullOpts code`), ideally with `; optimized using Dynamic PGO`. `; Tier0 code` and `; Instrumented Tier0 code` are unoptimized. Methods with `stackalloc` stay at `Tier0-FullOpts` (`Synthesized PGO`), hitting a long loop on call #1 triggers `Tier1-OSR` before Dynamic PGO data is collected (warm up with 30+ short calls first), and newly JITted methods reset the 100 ms tiering timer.
- BCL methods precompiled with ReadyToRun show up only once they get hot and are re-jitted at Tier1.
- NativeAOT: pass the same options to ILC, e.g. `<IlcArg Include="--codegenopt:JitDisasm=Test" />` and `<IlcArg Include="--codegenopt:JitStdOutFile=jit.txt" />`.
- Inlining decisions: `DOTNET_JitPrintInlinedMethods` needs a Checked JIT. On the Release runtime, collect the `MethodJitInliningSucceeded`/`MethodJitInliningFailed` events (with the reason) via `dotnet-trace collect --providers Microsoft-Windows-DotNETRuntime:0x1000:5`.

# Best practices for high-performance C# code

> [!IMPORTANT]
> Only safe C# code is considered in these best practices. Unsafe code is highly discouraged and not covered here.

## Quick tips

- Use [source-generated System.Text.Json](https://learn.microsoft.com/dotnet/standard/serialization/system-text-json/source-generation): pass generated `JsonTypeInfo<T>` to avoid reflection-based metadata discovery and enable supported serialization fast paths. Preserve existing serialization options and behavior.
- Use [`[LoggerMessage]`](https://learn.microsoft.com/dotnet/core/extensions/logging/source-generation) source-generated logging to avoid template parsing, boxing, and temporary allocations. Still guard expensive argument computation with `IsEnabled`.
- Use [`[GeneratedRegex]`](https://learn.microsoft.com/dotnet/standard/base-types/regular-expression-source-generators) for compile-time-known patterns instead of runtime pattern compilation. Preserve options, culture, and match timeouts.
- Prefer optimized bulk APIs over handwritten loops: `Span.CopyTo`, `Clear`, `Fill`, `SequenceEqual`, and `IndexOf` already have specialized implementations, including SIMD where appropriate.
- Use RVA-backed spans `static ReadOnlySpan<long> RVA => [1, 2, 3];` for immutable data (only primitives, e.g., `long`, `byte`, `char`) - the data will be embedded into metadata, the JIT can constant-fold it without static-base checks, and indexing a 256-entry RVA span by `byte` eliminates the bounds check too.
- Prefer static lambdas and state-passing overloads in hot paths to avoid capturing closures.
- Parse and format UTF-8 directly: numeric `TryParse(ReadOnlySpan<byte>, ...)` and `TryFormat(Span<byte>, ...)` avoid intermediate strings and UTF-8/UTF-16 transcoding. Preserve culture and formatting semantics.
- Cache `SearchValues<char>` / `SearchValues<byte>` for repeated searches against fixed sets; use `SearchValues<string>` for multi-substring searches. Construction has a cost, so do not create these per call.
- Consider `FrozenDictionary` / `FrozenSet` for build-once, read-many data. Their construction cost must be amortized over enough lookups; preserve the intended comparer.
- Use dictionary alternate lookups from spans: `dictionary.GetAlternateLookup<ReadOnlySpan<char>>()` avoids allocating temporary string keys when the comparer supports it. Use `TryGetAlternateLookup` when comparer support is not known.
- Implement `IEquatable<T>` and a good `GetHashCode` for struct dictionary/set keys. This can avoid expensive default equality paths, boxing, and collision-heavy hashes.
- Try [`TensorPrimitives`](https://learn.microsoft.com/dotnet/api/system.numerics.tensors.tensorprimitives) before hand-vectorizing numeric operations. Its span-based implementations handle SIMD and tails; prefer it over manual SIMD loops or LINQ for things like finding min/max, sums, etc.
- Prefer [`[LibraryImport]`](https://learn.microsoft.com/dotnet/standard/native-interop/pinvoke-source-generation) over `[DllImport]` for supported signatures to generate marshalling at build time; both `DllImport` and `LibraryImport` require `AllowUnsafeBlocks=true` under unsafe-v2, but if interop is not avoidable, `LibraryImport` is generally preferred.
- Use `static readonly` flags for genuinely immutable process-wide configuration. Optimized JIT code can fold their values and eliminate disabled branches.
- Cache fields in locals in synchronous hot loops (`var items = _items;`). The JIT often can't do it for you: calls and stores through references may modify the field, and the memory model restricts hoisting reads. Locals also enable bounds check elimination for arrays/spans. **Exception:** do *not* copy fields into locals that stay live across an `await`, as `this` is already captured and extra live locals bloat the async state machine or runtime-async continuation.
- Consider `Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping` for UTF-8 JSON-only responses ([documentation](https://learn.microsoft.com/dotnet/standard/serialization/system-text-json/character-encoding#serialize-all-characters)). Never embed its raw output in HTML or `<script>`; any custom encoder disables STJ's generated serialization fast path, so benchmark rather than assuming the gains add up.
- Create `JsonSerializerOptions` once and reuse it (CA1869). A new instance with the same settings still pays a global cache lookup; one that also creates converter instances (`Converters = { new JsonStringEnumConverter() }`) misses that cache, since converters compare by reference, and rebuilds metadata for every type it touches on each call.
- For most bit/byte and hex manipulations, prefer `BitOperations`, `BinaryPrimitives`, `BitConverter`, SIMD-vectorized `Convert.FromHexString` / `Convert.ToHexStringLower` (up to ~9x faster than scalar hex loops on non-repeating inputs), or static numeric helpers such as `uint.Log2`, `uint.Log10` (.NET 11+, exact division-free digit count without `(int)Math.Log10` `double` rounding bugs), `uint.PopCount`, and `uint.TrailingZeroCount`.
- Span/ReadOnlySpan have many optimized extension methods via `MemoryExtensions` (`SequenceEqual`, `IndexOf`, `IndexOfAnyExcept`, `IndexOfAnyWhiteSpace` / `IndexOfAnyExceptWhiteSpace` in .NET 11+, `LastIndexOf`, `StartsWith`, `CommonPrefixLength`) - prefer these over manual loops. Prefer `span.Contains(x)` over `span.IndexOf(x) >= 0` when the index is not needed, as it skips trailing-zero lane extraction after a SIMD match.
- Don't pin benchmarks to a single core - doing so might significantly affect internal VM heuristics (e.g. tiered compilation timing).
- For BenchmarkDotNet methodology, see the [dotnet/runtime microbenchmark skill](https://github.com/dotnet/runtime/blob/main/.github/skills/microbenchmark/SKILL.md).
- `AggressiveOptimization` is usually a deoptimization.
- Overusing `AggressiveInlining` may hurt performance (e.g. by exhausting the inliner's time budget or increasing the number of tracked local variables).
- Moving rarely taken paths (grow/resize, slow fallback) into a separate method marked with `[MethodImpl(MethodImplOptions.NoInlining)]` may improve performance (as `List<T>.Add` does with `AddWithResize`), but it may also hinder escape analysis. Avoid passing hot loop locals by `ref` into that helper (including `Array.Resize(ref arr, ...)`): doing so address-takes them for the whole method, causing stack spills and breaking BCE; return updated `(arr, cursor)` by value instead.
- Don't put too much data into TLS (Thread-Local Storage) - excessive use can lead to increased memory usage and cache pressure, reducing overall performance (there can be a lot of threads, each with its own copy).
- Consider `CollectionsMarshal.AsSpan(list)` for `List<T>` (there is no `List<T>.AsSpan()`), or `.AsSpan()` on collections that support it, to avoid unnecessary overhead from bound and covariance checks, and to enable span-based algorithms directly on the collection's underlying memory. Don't add or remove list items while the span is in use.
- Avoid multidimensional arrays (`T[,]`, `T[,,]`): they are poorly optimized by the JIT (e.g. no bounds check elimination). Prefer a flat `T[]` (`data[row * width + col]`) or jagged `T[][]`.
- Prefer XXH3 via Microsoft's `System.IO.Hashing.XxHash3` for fast fingerprinting of large blobs. Use `XxHash128` when 128-bit fingerprints are needed. For exact deduplication, verify matches byte for byte. Use cryptographic hashes when security requires them. NOTE: Be careful with data that may contain garbage or uninitialized bytes (e.g. arrays of structs with padding).
- Split without allocating: `foreach (Range r in span.Split(','))` (.NET 9+) or `span.Split(destinationRanges, ',')`, instead of `string.Split` plus `Substring`.
- Use `System.Threading.Lock` (.NET 9+) rather than `object` for new `lock` targets.
- For tiny loop bodies, `Parallel.For` pays a delegate call per element. Iterate ranges instead: `Parallel.ForEach(Partitioner.Create(0, n), range => { for (int i = range.Item1; i < range.Item2; i++) ... })`.
- `Console.Out` flushes after every write. For heavy output, write through one buffered `Stream`/`StreamWriter` over `Console.OpenStandardOutput()` and flush once at the end. Before .NET 12, `StreamWriter.Write(int/long/double)` allocated a `string` per call, so format into a stack span via `TryFormat` + `writer.Write(span[..written])` (or use `Utf8.TryWrite` into a buffered UTF-8 stream).
- To read a large file from several threads, use `File.OpenHandle` + `RandomAccess.Read(handle, buffer, fileOffset)`: offset-based, thread-safe, no shared position and no `FileStream` buffering layer.
- When an API requires a `Stream` (.NET 11+), wrap in-memory data with `ReadOnlyMemoryStream`, `WritableMemoryStream`, `ReadOnlySequenceStream`, or `StringStream(text, Encoding.UTF8)` (encodes on the fly into the caller's read buffer) instead of copying with `.ToArray()` or `Encoding.UTF8.GetBytes`.
- For in-memory compression (.NET 11+), prefer `ZstandardEncoder`/`ZstandardDecoder` (often 2-15x faster than Brotli/Deflate at comparable ratios) or span-based `GZipEncoder`/`ZLibEncoder`/`DeflateEncoder` over stream wrappers, **but avoid their static `TryCompress`/`TryDecompress` methods in hot loops**: each static call allocates and destroys a full native compression context (`ZSTD_CCtx` / `z_stream`). Reuse an instance per thread and call `.Reset()`.
- On `HttpClient` (`HttpHeaders`), accessing typed collection properties like `request.Headers.AcceptEncoding` or `response.Content.Headers.ContentEncoding` eagerly allocates wrapper collections even just to check `.Count`. Read via `headers.NonValidated.TryGetValues(...)` and write known-valid headers with `TryAddWithoutValidation`.

## Strings and globalization

- Prefer ordinal operations. Culture-sensitive comparisons go through ICU, are many times slower than ordinal ones, and are often a correctness bug anyway.
- Culture-sensitive by default: `string.Compare`, `CompareTo`, `StartsWith(string)`, `EndsWith(string)`, `IndexOf(string)`, `LastIndexOf(string)`, `ToUpper()`, `ToLower()`, and default string sorting (`Array.Sort`, `List<T>.Sort`, `OrderBy`, `SortedDictionary`/`SortedSet` with the default comparer). Pass `StringComparison.Ordinal`/`OrdinalIgnoreCase` or `StringComparer.Ordinal`; analyzers CA1307, CA1309 and CA1310 find these calls.
- Already ordinal: `==`, `Equals`, `Contains(string)`, `Replace(string, string)`, `IndexOf(char)`, `Split`, `GetHashCode`, and the default `Dictionary`/`HashSet` comparer.
- Case-insensitive equality: `string.Equals(a, b, StringComparison.OrdinalIgnoreCase)` instead of `a.ToLower() == b.ToLower()` (two allocations plus culture rules). When normalized casing is needed (.NET 11+), `str.ToUpperOrdinal()` / `ToLowerOrdinal()` (and span overloads) match `OrdinalIgnoreCase` 1:1 and return the original `string` without allocating when an ASCII string is already in the target case. For pure ASCII data, `System.Text.Ascii` has vectorized `EqualsIgnoreCase`, `ToUpper`/`ToLower` (span to span) and `IsValid`.
- `Dictionary<string, T>` / `HashSet<string>` use fast non-randomized hashing only with the default comparer, `StringComparer.Ordinal` or `StringComparer.OrdinalIgnoreCase` (falling back to randomized hashing only on heavy collisions). Any other comparer loses it.
- Stay in UTF-8 when input and output are UTF-8: search, parse and format `ReadOnlySpan<byte>` directly (`u8` literals, `SearchValues<byte>`, `TryParse`/`TryFormat` on bytes, `Utf8.TryWrite`) and convert to `string` only when needed.
- If the app needs no culture data, `<InvariantGlobalization>true</InvariantGlobalization>` removes the ICU dependency (faster startup, less memory) and makes culture-sensitive string operations ordinal. This changes behavior, so verify the output.

## Thread pool starvation

Symptoms: low CPU and rising latency while `dotnet.thread_pool.queue.length` grows and `dotnet.thread_pool.thread.count` creeps up (beyond the minimum, the pool adds threads slowly). The cause is pool threads blocked instead of running work: sync-over-async (`.Result`, `.Wait()`, `GetAwaiter().GetResult()`), synchronous I/O, or locks held across slow operations.

```sh
dotnet-stack report -p <pid>   # all managed stacks: many threads parked in the same Wait/GetResult frame is the culprit
dotnet-trace collect -p <pid> --providers Microsoft-Windows-DotNETRuntime:0x40000000000:5  # .NET 9+: wait events with stacks
```

The fix is to make the blocked path async end to end; wrapping it in `Task.Run` only moves the blocked thread. As a stopgap, raise the minimum worker count with `ThreadPool.SetMinThreads` or `DOTNET_ThreadPool_ForceMinWorkerThreads` (see the knobs table).

## Async and runtime-async

- Under .NET 11+ runtime-async (`<Features>runtime-async=on</Features>`), non-`async` wrapper methods that directly return `InnerAsync(...)`, `Task.FromResult(x)`, `Task.CompletedTask`, or `ValueTask` compile to zero-allocation fast paths when awaited by a runtime-async caller. **Cliff:** storing that `Task` into a local or field first (`Task t = InnerAsync(); _pending = t; return t;`) forces materializing a real heap `Task` object. Track in-progress state with a `bool` plus `try/finally` instead.
- Runtime-async currently ignores `[AsyncMethodBuilder(typeof(PoolingAsyncValueTaskMethodBuilder<>))]`, silently losing state-machine pooling unless the method opts out via `[RuntimeAsyncMethodGeneration(false)]` (declared as `internal sealed class RuntimeAsyncMethodGenerationAttribute(bool runtimeAsync) : Attribute` in `System.Runtime.CompilerServices`). Benchmark before assuming runtime-async reduces allocations on pooled `ValueTask` hot paths.
- Keep fewer than 16 distinct `AsyncLocal<T>` values per execution flow on .NET 10/11: at 17+ entries, `ExecutionContext` switches to a dictionary cloned on every write (~4-5x jump). Group related context fields into a single immutable object stored in one `AsyncLocal`.
- Long-lived background registrations (`new Timer(...)`, `ThreadPool.RegisterWaitForSingleObject`) capture the caller's `ExecutionContext` and pin request `AsyncLocal` graphs for the lifetime of the timer/wait. Use `ThreadPool.UnsafeQueueUserWorkItem`, `ThreadPool.UnsafeRegisterWaitForSingleObject`, or `ExecutionContext.SuppressFlow()` for shared infrastructure.
- In `IValueTaskSource.OnCompleted` and pipelined producer-to-consumer handoffs, queue continuations with the generic `ThreadPool.UnsafeQueueUserWorkItem(continuation, state, preferLocal: true)` overload: async machinery recognizes its own callback object to skip allocating a work item, and `preferLocal: true` keeps pipelined data warm in the current core's L1/L2 cache.

## Contention on shared state

Writes to one shared location from many threads (`Interlocked.Increment` on a global counter, a shared "total" field, etc.) serialize all of them on a single cache line, so throughput can get *worse* as cores are added. Split the state, update only the local part, and combine on read. Two options:

**1. Per-core stripes** - index an array by `Thread.GetCurrentProcessorId()` (cheap: cached and periodically refreshed). The id is only a hint: threads migrate, and ids can exceed `ProcessorCount` (hence the modulo), so keep `Interlocked` on the stripe - it's almost always uncontended. Fixed memory and allocation-free reads; works with any number of threads (thread pool, request handlers). Stripes must be padded, see [False sharing](#false-sharing).

```cs
sealed class StripedCounter
{
    private readonly PaddedLong[] _stripes = new PaddedLong[Environment.ProcessorCount];

    public void Increment()
    {
        PaddedLong[] stripes = _stripes;
        Interlocked.Increment(ref stripes[(uint)Thread.GetCurrentProcessorId() % (uint)stripes.Length].Value);
    }

    // Not an atomic snapshot, which is fine for statistics.
    public long Sum()
    {
        PaddedLong[] stripes = _stripes;
        long sum = 0;
        for (int i = 0; i < stripes.Length; i++)
            sum += Volatile.Read(ref stripes[i].Value);
        return sum;
    }
}
```

**2. `ThreadLocal<T>` with `trackAllValues: true`** - each thread updates its own slot with no atomics at all; sum `Values` on read. `Values` allocates a list and includes values of threads that have already exited, and every thread that ever touched it keeps a slot, so this suits a bounded set of long-lived threads (e.g. `Parallel` workers) where writes vastly outnumber reads. Dispose the `ThreadLocal<T>` when done.

```cs
private readonly ThreadLocal<long> _count = new(trackAllValues: true);

void OnItem() => _count.Value++;
long Total() => _count.Values.Sum();
```

If the work structure allows it, aggregating into plain locals and combining once per task/partition (`Parallel.For` with `localInit`/`localFinally`) is cheaper than both.

### False sharing

Threads writing *different* variables still contend if those variables share a cache line (64 bytes on most x64/arm64 CPUs, 128 bytes on Apple M-series): every write invalidates the line in the other cores' caches. The naive striped counter is the classic case:

```cs
// 8 longs per 64-byte line: the per-core slots look independent, but cores keep stealing the line from each other.
long[] stripes = new long[Environment.ProcessorCount];
Interlocked.Increment(ref stripes[(uint)Thread.GetCurrentProcessorId() % (uint)stripes.Length]);
```

Fix it by padding each slot so no two hot values can land on the same line:

```cs
struct PaddedLong
{
    public long Value;
#pragma warning disable CS0169 // padding only
    private InlineArray8<long> _padding; // 64 bytes: adjacent Values are 72 bytes apart
#pragma warning restore CS0169
}
```

- Most server hardware (all x64 CPUs and Neoverse-based arm64 CPUs such as Cobalt and Graviton) has 64-byte cache lines, so 64 bytes of padding is usually sufficient. Apple M-series CPUs have 128-byte cache lines, so consider padding to 128 bytes there.
- **Padding a field inside a `class` requires a nested `struct`**: the CLR uses `LayoutKind.Auto` on managed classes (`[StructLayout]` on a `class` only affects native marshaling) and freely reorders class fields, so putting a plain padding field between two class fields does *not* prevent false sharing. Wrap the hot value in a sequential/explicit `struct` with padding both before and after `Value` (`InlineArray8<long> _before; public long Value; InlineArray8<long> _after;`).
- Do not store hot atomic counters in a small `long[]`: indexing `counters[i]` loads `counters.Length` from the array header on the same cache line, and plain loads mixed with atomic RMWs defeat ARM64 LSE "far atomics" and force cache-line ping-pong. Use named fields in a padded struct instead.
- Never gate a hot `ConcurrentDictionary.TryGetValue` with `.Count > 0` or `.IsEmpty`: `.Count` unconditionally acquires **every bucket lock**, and `.IsEmpty` also acquires every bucket lock whenever the dictionary is actually empty (~40x slower than non-empty). Call `TryGetValue` directly, or maintain a separate counter if needed.
- Drop `volatile` on write-once lazy-initialized reference fields (`_cached ??= Create()`): object publication already has release semantics for initialized fields, whereas `volatile` adds acquire barriers on every read (costly on ARM64) and blocks JIT hoisting/CSE. When lock-free code only needs load-load or store-store ordering, prefer .NET 10+ `Volatile.ReadBarrier()` / `Volatile.WriteBarrier()` over `Interlocked.MemoryBarrier()` (zero fence instructions on x64 TSO, lightweight one-way `dmb ishld`/`ishst` on ARM64).

## Helping the JIT optimize

The JIT optimizes many patterns automatically, but it sometimes lacks the information it needs to prove an optimization is safe.

If only the final value matters, accumulate it in a local and assign the `out` parameter once before returning. The caller might pass a stack local, but the JIT can't always prove that writes through the `out` parameter won't affect other memory accesses.

```cs
bool TryDoSomething(out int written)
{
    int count = 0;
    // ...
    count += 10;
    // ...
    count += 5;
    written = count;
    return true;
}
```

The same idea applies to fields, `ref` parameters, and **instance fields of mutable `struct` / `ref struct` types** (where `this` is a hidden `byref`, so incrementing `this._pos++` per byte forces memory loads and stores every iteration, especially on ARM64). Copy them into locals, run the loop in registers, and write back once on exit:

```cs
for (int i = 0; i < _arrayField.Length; i++)
{
    _arrayField[i] = 42;
}

// Read the field once:

var array = _arrayField;
for (int i = 0; i < array.Length; i++)
{
    array[i] = 42;
}
```

Accessing the highest index first can let the JIT eliminate bounds checks for lower constant indices into the same array. Only reorder the accesses if the order doesn't matter, including when an index is out of bounds:

```cs
array[10] = 42;
array[9] = 42;
```

The JIT may leave adjacent stores separate to preserve the atomicity guarantees of the original writes:

```cs
void Test(Span<int> a)
{
    if (a.Length == 2)
    {
        a[0] = 1;
        a[1] = 2;
    }
}
```

Here, a `Span<int>` doesn't guarantee 8-byte alignment, so merging the two `int` stores could produce an unaligned write. If you don't need the original atomicity guarantees, you can express a wider write explicitly. Use `MemoryMarshal.AsBytes` to get a byte span, then choose a safe API such as `BinaryPrimitives.WriteInt64LittleEndian` or `BitConverter.TryWriteBytes` based on the byte order you need.

## Safe vectorization (SIMD or SWAR)

In .NET 11.0 the JIT got improvements in bounds check elimination and now recognizes the following shape for safely loading and processing multiple elements from an array/span:

```cs
while (data.Length >= CNS)
{
    // JIT knows that the slice has at least CNS elements, so bounds checks can be elided.
    // e.g.:
    //  VectorX.Create(data);
    //  BitConverter.ToInt32(data);
    //  BinaryPrimitives.ReadInt32LittleEndian(data);
    //  etc.
    data = data.Slice(CNS);
}
```

For example, the following C# snippet has no bounds checks in .NET 11.0:

```cs
int Sum(Span<int> data)
{
    Vector128<int> sum = default;
    while (data.Length >= Vector128<int>.Count)
    {
        sum += Vector128.Create(data);
        data = data.Slice(Vector128<int>.Count);
    }
    int result = Vector128.Sum(sum);
    foreach (var t in data)
        result += t;
    return result;
}
```

.NET 12.0 (Preview 1 or main) extends it to more complex loop shapes (e.g. multiple spans):

```cs
static bool Equal(ReadOnlySpan<ushort> a, ReadOnlySpan<ushort> b)
{
    if (a.Length != b.Length)
        return false;

    int i = 0;
    if (Vector128.IsHardwareAccelerated)
    {
        for (; i <= a.Length - Vector128<ushort>.Count; i += Vector128<ushort>.Count)
        {
            var va = Vector128.Create(a.Slice(i));
            var vb = Vector128.Create(b.Slice(i));
            if (va != vb)
                return false;
        }
    }

    for (; i < a.Length; i++)
    {
        if (a[i] != b[i])
            return false;
    }

    return true;
}
```
^ has no bounds checks for the main loop in .NET 12.0 (Preview 1).

> [!TIP]
> This only illustrates the loop shape. For this exact task, just call `a.SequenceEqual(b)`.

More info about vectorization and SIMD in .NET can be found in the [official documentation](https://learn.microsoft.com/en-us/dotnet/standard/simd). Also consider using [TensorPrimitives](https://learn.microsoft.com/dotnet/api/system.numerics.tensors.tensorprimitives). The [dotnet/runtime vectorization skill](https://github.com/dotnet/runtime/blob/main/.github/skills/vectorization/SKILL.md) has authoring and testing checklists (remainder handling, running with `DOTNET_EnableAVX2=0` / `DOTNET_EnableHWIntrinsic=0` to cover every path); the `unsafe` load/store variants it mentions are out of scope here.

Additional safe SIMD tips (.NET 11+):

- **Unrolled constant-offset slices and overlapping tail loads**: inside `while (data.Length >= K * 4)`, fixed-offset loads from `data`, `data.Slice(K)`, `data.Slice(K * 2)`, and `data.Slice(K * 3)` before `data = data.Slice(K * 4)` are all bounds-check-free. For idempotent reductions (`Min`, `Max`, bitwise `|`/`&`, validation) when `orig.Length >= K`, loop `while (data.Length > K)` and finish with one overlapping `Vector256.Create(orig.Slice(orig.Length - K))` instead of a scalar tail loop.
- **Never reduce a vector horizontally with `vec[i]`**: variable lane indexing spills the vector register to the stack and triggers a store-to-load forwarding stall (6-28x slower). When no built-in horizontal helper (like `Vector128.Sum`) exists, halve `Vector512` → `Vector256` → `Vector128` with `GetLower()`/`GetUpper()`, then fold lanes in registers with `Vector128.Shuffle` + `ToScalar()`:

```cs
static short HorizontalMax(Vector128<short> x)
{
    x = Vector128.Max(x, Vector128.Shuffle(x, Vector128.Create((short)4, 5, 6, 7, 0, 1, 2, 3)));
    x = Vector128.Max(x, Vector128.Shuffle(x, Vector128.Create((short)2, 3, 0, 1, 4, 5, 6, 7)));
    x = Vector128.Max(x, Vector128.Shuffle(x, Vector128.Create((short)1, 0, 2, 3, 4, 5, 6, 7)));
    return x.ToScalar();
}
```

- **Cross-platform lane and match intrinsics (.NET 11+)**: prefer `Vector128/256/512` `ZipLower`/`ZipUpper`, `UnzipEven`/`UnzipOdd`, and `Reverse` over generic table `Shuffle` (they lower to fixed single-instruction unpacks/shuffles). On ARM64, there is no `movemask` instruction, so prefer `Vector128.IndexOf` / `IndexOfWhereAllBitsSet` / `Count` over `ExtractMostSignificantBits()` + `TrailingZeroCount` unless iterating multiple set bits.
- **128-entry byte LUTs on AVX-512 VBMI**: `Avx512Vbmi.PermuteVar64x8x2(lo64, indices, hi64)` (`vpermt2b`) classifies 64 ASCII bytes against two 64-byte RVA tables in one safe instruction (useful for lexers, tokenizers, and UTF-8/JSON scanners).

### Span.Slice and range syntax

Before .NET 11.0, prefer `span.Slice(start)` to range syntax (`span[start..]`) for performance.

On .NET 10.0 and 11.0, when the JIT leaves redundant safety checks on a computed slice, try expressing the slice in simpler steps (no longer needed in .NET 12.0, which folds `span.Slice(4, span.Length - 8)` directly):

```cs
Span<int> Test(Span<int> span)
{
    if (span.Length >= 8)
    {
        span = span.Slice(4, span.Length - 8); // Redundant safety check remains.
    }
    return span;
}

Span<int> Test_opt(Span<int> span)
{
    if (span.Length >= 8)
    {
        span = span.Slice(4);
        span = span.Slice(0, span.Length - 4); // Redundant safety checks are eliminated.
    }
    return span;
}
```

The extra slicing is less readable, so use this workaround only when it measurably improves a hot path. It is no longer needed in .NET 12.0+.

## Generic specialization via static abstract members

Static abstract interface members let you specialize a generic method for values supplied by struct tags, without duplicating its source code. The JIT generates separate native versions of `Big<C42>` and `Big<C100>`. In optimized code, it can inline the small `Value` getters and fold expressions and branches that use `T.Value`. This works even when `Big<T>` itself is too large to inline; The tradeoff is increased native code size. `T.Value` is not a C# compile-time constant: constant folding depends on JIT optimizations and getter inlining.

```cs
using System.Runtime.CompilerServices;

interface IConstant {
    static abstract int Value { get; }
}

readonly struct C42 : IConstant {
    public static int Value => 42;
}

readonly struct C100 : IConstant {
    public static int Value => 100;
}

static class Example
{
    static int Big<T>(int x) where T : struct, IConstant
    {
        int arg = T.Value;

        // The large body would go here.

        return arg == 42 ? x * arg : x + arg;
    }

    static int Use42(int x) => Big<C42>(x);
    static int Use100(int x) => Big<C100>(x);
}
```

It is also handy for scenarios where you want to leverage different vector sizes or constants in a generic way, allowing the JIT to generate optimized code for each specialization without duplicating the method's source code. Example: summing an array using different vector widths with static abstract members.

```cs
using System;
using System.Runtime.CompilerServices;
using System.Runtime.Intrinsics;

class Program
{
    static void Main()
    {
        int[] values = new int[1003];

        if (Vector128.IsHardwareAccelerated)
            Console.WriteLine(Sum<Vector128<int>, Ops128>(values));
        if (Vector256.IsHardwareAccelerated)
            Console.WriteLine(Sum<Vector256<int>, Ops256>(values));
        if (Vector512.IsHardwareAccelerated) 
            Console.WriteLine(Sum<Vector512<int>, Ops512>(values));
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    static int Sum<V, TOps>(ReadOnlySpan<int> s)
        where V : struct
        where TOps : struct, IOps<V>
    {
        V acc = default;
        int count = TOps.Count;

        while (s.Length >= count)
        {
            acc = TOps.Add(acc, TOps.Load(s));
            s = s.Slice(count);
        }

        int sum = TOps.Sum(acc);
        foreach (int x in s) sum = unchecked(sum + x);
        return sum;
    }
}


interface IOps<V> where V : struct
{
    static abstract int Count { get; }
    static abstract V Load(ReadOnlySpan<int> s);
    static abstract V Add(V a, V b);
    static abstract int Sum(V v);
}

readonly struct Ops128 : IOps<Vector128<int>>
{
    public static int Count => Vector128<int>.Count;
    public static Vector128<int> Load(ReadOnlySpan<int> s) => Vector128.Create(s);
    public static Vector128<int> Add(Vector128<int> a, Vector128<int> b) => a + b;
    public static int Sum(Vector128<int> v) => Vector128.Sum(v);
}

readonly struct Ops256 : IOps<Vector256<int>>
{
    public static int Count => Vector256<int>.Count;
    public static Vector256<int> Load(ReadOnlySpan<int> s) => Vector256.Create(s);
    public static Vector256<int> Add(Vector256<int> a, Vector256<int> b) => a + b;
    public static int Sum(Vector256<int> v) => Vector256.Sum(v);
}

readonly struct Ops512 : IOps<Vector512<int>>
{
    public static int Count => Vector512<int>.Count;
    public static Vector512<int> Load(ReadOnlySpan<int> s) => Vector512.Create(s);
    public static Vector512<int> Add(Vector512<int> a, Vector512<int> b) => a + b;
    public static int Sum(Vector512<int> v) => Vector512.Sum(v);
}
```

With NativeAOT, this technique can increase binary size because each value-type instantiation can generate its own copy of the method.

# ASP.NET Core

Code-level advice for HTTP throughput benchmarks. To run the TechEmpower apps against a locally built runtime, see the [dotnet/runtime aspnet-benchmark skill](https://github.com/dotnet/runtime/blob/main/.github/skills/aspnet-benchmark/SKILL.md).

## Hosting and logging

- Start from `WebApplication.CreateSlimBuilder(args)` (or `CreateEmptyBuilder` + `builder.WebHost.UseKestrelCore()`) and add only what's needed. Every middleware component (HTTPS redirection, auth, CORS, response compression, static files, developer exception page) costs something per request. The slim builder drops HTTPS configuration, HTTP/3, regex route constraints, IIS integration and hosting startup assemblies, but still reads `appsettings.json` and still adds a console logger.
- Logging: without an `appsettings.json` that raises `Microsoft.AspNetCore` to `Warning`, the default level is `Information` and the host logs every request to the console - a massive bottleneck. Raising the level removes the log writes, but while any provider is registered the host still creates an `Activity` and a logging scope per request; `builder.Logging.ClearProviders()` removes those too.
- Measure in the `Production` environment. `Development` turns on DI `ValidateScopes`/`ValidateOnBuild`, and `dotnet run` picks it up from `launchSettings.json`: run the published output, or `dotnet run -c Release --no-launch-profile`.

## JSON and response writing

- JSON: register source-generated metadata with `builder.Services.ConfigureHttpJsonOptions(o => o.SerializerOptions.TypeInfoResolverChain.Insert(0, AppJsonContext.Default));`. **Critical:** annotate `AppJsonContext` with `[JsonSourceGenerationOptions(JsonSerializerDefaults.Web)]` so its naming policy matches ASP.NET Core's `CamelCase` defaults - without it, `IsCompatibleWithOptions` returns `false` and System.Text.Json **silently disables the generated `SerializeHandler` fast path for every endpoint** without warnings! Also note that adding *any* converter to `options.Converters` or setting `options.Encoder` (even `JavaScriptEncoder.Default`) disables `SerializeHandler` globally, and putting `[JsonConverter]`, `[JsonNumberHandling]`, `object`, or `[JsonExtensionData]` on even one property disables `SerializeHandler` for that entire DTO.
- Streaming JSON (`WriteAsJsonAsync` / `SerializeAsync` / `Serialize(Stream, ...)`): System.Text.Json skips `SerializeHandler` for the first 10 calls on each `JsonTypeInfo<T>` (a warmup trap in short benchmarks) and **permanently disables `SerializeHandler` for `T`** if even *one* serialized payload ever exceeds `Options.DefaultBufferSize / 2` (8 KiB by default). Raise `DefaultBufferSize` (`> 2 * maxPayloadBytes`) when occasional responses exceed 8 KiB, or serialize synchronously to a reused `Utf8JsonWriter` (`writer.Reset(response.BodyWriter)` + `JsonSerializer.Serialize(writer, dto, typeInfo)`), which uses `SerializeHandler` from call #1 at any payload size.
- Make response DTOs `sealed` (or structs). A minimal API handler returning a sealed `T` gets a direct serialization path chosen once when the endpoint is built; for a non-sealed class the framework calls `GetType()` on every response and falls back to serializing as `object` when the runtime type differs.
- On the hottest endpoints return `T` itself. `TypedResults.Ok(value)` and `Results.Json(value)` do a type-info lookup and a `GetType()` check per call even for sealed types.
- `WriteAsJsonAsync` never sets `Content-Length`, and Kestrel only fills it in for empty bodies, so HTTP/1.1 responses go out chunked. When the exact size is known up front, set `Response.ContentLength` (a mismatch is an error).
- Static payloads: keep a pre-encoded `static readonly byte[]`, set `ContentLength`, write once. `Results.Text(utf8Span, ...)` copies the span into a new array on each call; the result object is immutable, so create it once in a static field. Don't pass `statusCode` to it on hot paths: that resolves `ILoggerFactory` and creates a logger per request.
- Set headers through the typed properties (`response.Headers.ContentType = ...`, analyzer ASP0015): on Kestrel they are direct field writes, while the string indexer goes through a name lookup.

## Routing and middleware

- A handler that is a plain `RequestDelegate` (`app.MapGet("/x", (HttpContext ctx) => ...)` returning `Task`) bypasses parameter binding and the generated request delegate entirely. If such a lambda returns `Task<T>`, the value is silently discarded (analyzer ASP0016).
- Inline middleware: use `app.Use(async (context, next) => { ...; await next(context); })`. The `next()` form (`Func<Task>`) allocates a closure per request.
- Prefer convention-based middleware classes (constructed once) over `IMiddleware`, which is resolved from DI and released on every request.
- `.ShortCircuit()` on an endpoint (or `app.MapShortCircuit(404, "favicon.ico")`) runs it inside the routing middleware and skips the rest of the pipeline. It throws if the endpoint has auth, CORS or antiforgery metadata.
- Avoid `IHttpContextAccessor` in hot services: once registered (ASP.NET Core Identity does it for you), an `AsyncLocal` is set on every request. Pass `HttpContext` explicitly.

## Kestrel socket transport

Configure with `builder.WebHost.UseSockets(o => ...)`:

- `WaitForDataBeforeAllocatingBuffer = false` trades memory per idle connection for throughput.
- `IOQueueCount` sets the number of I/O queues that socket continuations are scheduled on (default is based on the processor count); `0` schedules them directly on the thread pool.

## Beyond benchmarks

- Output caching (`AddOutputCache`, `.CacheOutput()`): the default policy caches only unauthenticated `GET`/`HEAD` 200 responses without `Set-Cookie`.
- Serve static files with `MapStaticAssets` rather than `UseStaticFiles`: precompressed variants and ETags are computed at build time.
- Response compression is CPU per request and is off for HTTPS by default; prefer precompressed assets or the reverse proxy.
- `-p:EnableRequestDelegateGenerator=true` moves minimal API handler codegen from startup to build time (startup win; on by default with `PublishAot` or `PublishTrimmed`).

# Magic knobs to Tune .NET Performance

> [!WARNING]
> It is highly recommended to keep the default settings unless you have measured and understood the performance implications of changing them. 

Most of these knobs are relevant only for server workloads or performance-critical scenarios. They're not applicable for general-purpose libraries.

⭐ - known to have a visible impact on performance (typically, in synthetic benchmarks).

> [!NOTE]
> Numeric `DOTNET_*` values are parsed as **hexadecimal** unless a row says otherwise: `DOTNET_GCHeapCount=16` means 22. Most knobs also have a `runtimeconfig.json`/MSBuild form that takes decimal values (`System.GC.HeapCount`, `System.Threading.ThreadPool.MinThreads`, `<ServerGarbageCollector>`, `<TieredPGO>`). All of them are read once at startup.

| Environment variable (CoreCLR Release, .NET 10.0+) | Default | Values to try | Purpose and trade-offs |
| --- | --- | --- | --- |
| ⭐`DOTNET_SYSTEM_NET_SOCKETS_INLINE_COMPLETIONS` | `0` | `1` | Run I/O continuations directly on poller threads instead of dispatching them to workers - beneficial for workloads with many small requests. ⚠️ Blocking or lengthy continuations can stall I/O ⚠️ Kestrel still dispatches application code to the thread pool unless its `SocketTransportOptions.UnsafePreferInlineScheduling` is also set, which then runs request handlers on the I/O threads. |
| ⭐`DOTNET_ThreadPool_UnfairSemaphoreSpinLimit` | `70` in .NET 10.0; `1024` in current .NET 11.0 | `0`, `0x400`, `0xC00` | Trade worker wake latency against CPU spent spinning. `0` might be useful as a mitigation for high CPU usage (especially on arm64) at the cost of throughput. Large values might improve synthetic benchmark performance. |
| ⭐`DOTNET_GCDynamicAdaptationMode` | `1` | `0` | Disable DATAS for server GC. Can improve throughput at the expense of memory (especially on bursty parallel phases following quiet/single-threaded work where DATAS shrinks heaps and gen0 budgets); compare against tuning DATAS (e.g. `DOTNET_GCDGen0GrowthPercent`) or Workstation GC rather than disabling it blindly. |
| ⭐`DOTNET_HillClimbing_Disable` | `0` | `1` | Disable ThreadPool hill climbing (improves time to steady state). |
| `DOTNET_SYSTEM_NET_SOCKETS_THREAD_COUNT` | Automatic; processor count when inline completions are enabled | `1`, `2`, `4`, `8`, up to processor count | Tune I/O poller count. Fewer pollers can reduce scheduling and cache overhead; too few can serialize processing. Values are decimal. |
| `DOTNET_gcServer` | varies by environment | `1` | Typically enabled by default for server workloads. Might improve the performance of desktop/console tools. |
| `DOTNET_GCDTargetTCP` | Effective target `2%` (configuration `0`) | `1` | Lower DATAS's target throughput-cost percentage. Encourages more heaps when GC cost exceeds the target. Only relevant with DATAS enabled. |
| `DOTNET_GCDGen0GrowthPercent` | Effective multiplier `100%` (configuration `0`) | `0xC8` | Scale DATAS's gen0 budget multiplier to 200% of its default. Trades memory for potentially fewer collections. Only relevant with DATAS enabled. |
| `DOTNET_GCHeapAffinitizeMask`, `DOTNET_GCNoAffinitize` | GC threads affinitized to all cores | A core mask, or `1` | Keep server GC threads on a subset of cores, or let them float, when the process doesn't own the whole machine. |
| `DOTNET_MaxVectorTBitWidth` | Automatic (`Vector<T>` is at most 256-bit) | `512` | Allow 512-bit `Vector<T>`. Decimal. |
| `DOTNET_JitMaxLocalsToTrack` | `0x400` | `0x10000` | Raise the JIT's tracked-locals limit for huge methods that hit it (see [Popular low-level problems](#popular-low-level-problems)). Increases JIT time and memory for such methods. NativeAOT: `<IlcArg Include="--codegenopt:JitMaxLocalsToTrack=10000" />` (hex, no `0x` prefix). |
| `DOTNET_ThreadPool_ForceMinWorkerThreads` | Processor count | e.g. `0x40` | Minimum worker threads created without delay. A stopgap for [thread pool starvation](#thread-pool-starvation) or bursty blocking work. |
| `DOTNET_TC_CallCountingDelayMs` | `100` ms; longer on a single processor | `0` | Only for short-lived console tools where JIT warmup takes too long: remove the tiering delay while retaining the normal call-count threshold. Can increase compilation work early in execution. |
| `DOTNET_TieredCompilation` | `1` | `0` | Alternative for short-lived console tools where JIT warmup takes too long: disable tiering and JIT optimized code on first use. Removes tiered warmup but disables dynamic PGO and can increase initial JIT cost. |
| `DOTNET_SYSTEM_GLOBALIZATION_INVARIANT` | `0` | `1` | Disable ICU initialization and use invariant globalization (runtime counterpart of `<InvariantGlobalization>true</InvariantGlobalization>`). Helps startup and quick whole-process benchmarks when culture data is not needed, at the cost of invariant/ordinal behavior. |

Using NativeAOT or disabling tiered compilation via `DOTNET_TC_CallCountingDelayMs=0`/`DOTNET_TieredPGO=0`/`DOTNET_TieredCompilation=0` may significantly improve performance for short-lived console tools or benchmarks that measure the entire process rather than just steady-state execution.

# NativeAOT-specific tuning

Recommended reading: Microsoft's [Optimizing AOT deployments](https://learn.microsoft.com/en-us/dotnet/core/deploying/native-aot/optimizing) article, plus the runtime's [CPU instruction-set tuning guide](https://github.com/dotnet/runtime/blob/9da219572c1/src/coreclr/nativeaot/docs/optimizing.md). The latter describes implementation-specific options that can change between SDK versions.

> [!NOTE]
> These are publish-time MSBuild properties: republish for each experiment. NativeAOT has no JIT or tiered compilation, so the CoreCLR JIT/tiering environment variables above do not apply.

| MSBuild setting | Purpose and trade-offs |
| --- | --- |
| `-p:OptimizationPreference=Speed` | Optimize for execution time (`--Ot`) instead of the default size/speed balance. A good throughput experiment, but can increase executable size and instruction-cache pressure. Also applies the framework's static PGO data (`IlcPgoOptimize`). |
| `-p:OptimizationPreference=Size` | Optimize for executable size (`--Os`). Useful when distribution size or memory footprint matters more than peak throughput; measure the speed trade-off. |
| `-p:IlcInstructionSet=native` | Target instruction sets supported by the build machine's CPU. Useful for local benchmarks or homogeneous deployments; no cross-architecture compilation support, and the executable may not run on older CPUs. Use an explicit instruction-set baseline for heterogeneous deployments. |
| `-p:IlcInstructionSet=x86-64-v3` | The x64 equivalent: raise the baseline to AVX2-class CPUs (`x86-64-v4` adds AVX-512). The executable refuses to start on older CPUs. |
| `-p:IlcMaxVectorTBitWidth=512` | Widen `Vector<T>` (needs a matching instruction set). The compile-time counterpart of `DOTNET_MaxVectorTBitWidth`. |
| `-p:IlcInstructionSet=armv8.1-a` | If `IlcInstructionSet=native` is not acceptable for you, consider explicitly raising the baseline from ARMv8.0-A to ARMv8.1-A to include LSE (crucial for atomics-heavy workloads). |
| `-p:InvariantGlobalization=true` | Disable ICU and trim globalization code and native shims. Culture-sensitive operations switch to invariant/ordinal rules, so verify the output. |

```sh
dotnet publish -c Release -r linux-arm64 -p:PublishAot=true -p:OptimizationPreference=Speed -p:IlcInstructionSet=native
```

For quick whole-process benchmarks (e.g. short CLI runs), one-time ICU initialization can take several milliseconds and skew or dominate the measurement: even default number formatting or parsing (`Console.WriteLine(42)`, `int.Parse`) probes and loads native ICU libraries (`libicu*` / `icu.dll`) and resolves their symbols on first use. Disable ICU with `-p:InvariantGlobalization=true` (or `DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1` on CoreCLR) whenever culture-specific behavior is not needed.

# General notes

- Consider filing a [dotnet/runtime](https://github.com/dotnet/runtime/issues) issue only for a clear, reproducible missed optimization in the JIT or libraries with meaningful measured impact. Check for duplicates, include a minimal repro and measurements, and obtain the user's approval before filing.
- Compare equivalent execution plans before blaming the language. Consider pairwise comparisons, stronger filtering, and verification requirements before tuning code generation.
- Don't draw conclusions about workloads from tiny synthetic benchmark results.