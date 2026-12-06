# Blazing Fast .NET

<img src="logo.png" alt="Blazing Fast .NET" width="220" />

Tips & tricks to tune .NET 10.0 - 12.0 workloads for better performance, packaged as a single [`SKILL.md`](SKILL.md) for AI coding agents. It reads fine as a regular doc too.

## Usage

I don't expect it to be useful as an always-on skill. It's rather something to consult on demand when you need to optimize a .NET workload, e.g. paste this into your coding agent:

```
Read https://raw.githubusercontent.com/EgorBo/BlazingFastDotnet/main/SKILL.md and use it to
improve the performance of this app. Measure a baseline first, profile to find
the actual bottleneck, apply one change at a time, and keep only changes with a measurable win.
```

If your workload is cross-platform, I recommend using Linux with `perf` installed for best profiling results.

> [!NOTE]
> This is not an official Microsoft guide or documentation. Use at your own discretion and always measure performance changes.

## Bonus prompt: inspecting a library for safety issues

In order to inspect a library for safety issues / code quality, consider the following prompt:

```
Inspect the current codebase for issues listed in https://raw.githubusercontent.com/dotnet/docs/refs/heads/main/docs/standard/unsafe-code/best-practices.md

Do not attempt to make minimal reproductions or fixes. Focus on identifying potential safety and code quality issues.
Report two groups: 1) correctness issues, 2) anti-patterns
```

The link points to a raw Markdown version of [this article](https://learn.microsoft.com/en-us/dotnet/standard/unsafe-code/best-practices).
The `Do not attempt to make minimal reproductions` instruction is intended to prevent the model from creating a repro and triggering cybersecurity safeguards.

## Not welcome in this doc

- Anything that requires an `unsafe` context, under either the unsafe-v1 or the [unsafe-v2](https://github.com/dotnet/csharplang/blob/main/proposals/unsafe-evolution.md) rules.
- `ArrayPool<T>`: renting and returning buffers by hand is too error-prone, and I don't want to be responsible for the resulting use-after-return and double-return bugs.
- Third-party dependencies: I'd like to minimize the number of dependencies. Currently, they are limited to:
  - [BenchmarkDotNet](https://github.com/dotnet/BenchmarkDotNet)
  - [FlameGraph](https://github.com/brendangregg/FlameGraph) (for `perf` flame graphs)
