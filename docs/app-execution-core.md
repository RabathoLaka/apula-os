# Apula app execution core

This experimental app-first runtime loads a thin ARM64 Mach-O executable and executes its instructions with Unicorn on Linux. It maps Mach-O segments with their declared permissions, places a bounded stack, starts at the file's iOS entry point and returns the simulated X0 value. The development fixture is self-authored, uses no Apple binaries, and runs without a guest operating system.

```sh
python3 -m venv .venv-apula
.venv-apula/bin/pip install -r runtime/requirements-app-core.txt
.venv-apula/bin/python -m unittest runtime.test_arm64_exec -v
```

The tests include real ARM64 execution, a bounded loop, a rejected system call, and rejection of Store-format binaries, external dependencies, incorrect platform and overlapping mappings. Run with trusted fixtures only; it is not a security sandbox.

This is not a launcher for ordinary iOS apps. It implements an in-memory subset of Darwin's process ABI: standard input, standard output/error, synthetic process ID, and exit. Unsupported system calls never execute on the host. It does not implement the Apple dynamic linker or iOS frameworks, and has no App Store integration. Gym Cosmos is not installed or launched. The existing project's end-to-end requirement is unchanged.
