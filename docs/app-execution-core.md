# Apula app execution core

This experimental app-first runtime loads a thin ARM64 Mach-O executable and executes its instructions with Unicorn on Linux. It maps Mach-O segments with their declared permissions, places a bounded stack, starts at the file's iOS entry point and returns the simulated X0 value. The development fixture is self-authored, uses no Apple binaries, and runs without a guest operating system.

```sh
python3 -m venv .venv-apula
.venv-apula/bin/pip install -r runtime/requirements-app-core.txt
.venv-apula/bin/python -m unittest runtime.test_arm64_exec -v
```

The tests include real ARM64 execution, a bounded loop, a rejected system call, and rejection of Store-format binaries, unimplemented external dependencies, incorrect platform and overlapping mappings. Run with trusted fixtures only; it is not a security sandbox.

This is not a launcher for ordinary iOS apps. It implements an in-memory subset of Darwin's process ABI: standard input, standard output/error, synthetic process ID, and exit. Unsupported system calls never execute on the host. It does not load Apple's dynamic linker or iOS frameworks, and has no App Store integration. Gym Cosmos is not installed or launched. The existing project's end-to-end requirement is unchanged.

## Run an app package

For a trusted, self-authored IPA with an Apula-compatible freestanding executable:

```sh
.venv-apula/bin/python -m runtime.app_bundle --inspect Fixture.ipa
.venv-apula/bin/python -m runtime.app_bundle Fixture.ipa
.venv-apula/bin/python -m unittest runtime.test_app_bundle -v
```

The launcher finds the top-level app, reads its XML or binary Info.plist, resolves the declared executable and runs it directly from the package. It does not extract files to disk. Inspection validates that the executable is supported; the reported minimum OS is package metadata, not a claim that the runtime implements that version. Device iOS bundles that depend on unimplemented libraries or Store encryption still require a supported environment.

## Limited dynamic imports

Apula can relocate pointers and resolve four functions from a synthetic libSystem surface: `_getpid`, `_read`, `_write` and `_exit`. The implementation handles a subset of ARM64 [chained fixups](https://github.com/apple-oss-distributions/dyld/blob/main/include/mach-o/fixup-chains.h). Imports route to Apula's existing guest process services, not host libc or Apple binaries. Guest read/write return -1 on error; libc errno storage is not implemented. The runtime rejects unknown imports, weak bindings, multi-start chains, legacy opcodes, and other unsupported formats.

```sh
.venv-apula/bin/python -m unittest runtime.test_chained_fixups -v
```

The fixture is a self-authored Mach-O whose ARM64 code calls through a bound pointer and receives the guest process ID. This is not general dynamic linkage or support for off-the-shelf iOS apps.

## Reproduce the packaged launch

The repository builds a self-authored sample IPA without an Apple SDK or downloaded app. Its ARM64 entry point calls dynamically imported `write` and prints a line from inside the app package:

```sh
.venv-apula/bin/python -m runtime.demo_ipa ApulaDemo.ipa
.venv-apula/bin/python -m runtime.app_bundle --inspect ApulaDemo.ipa
.venv-apula/bin/python -m runtime.app_bundle ApulaDemo.ipa
```

This exercises the package reader, Mach-O loader, fixups, guest CPU and process I/O together. The demo is not an App Store download and is not proof of Gym Cosmos support.
