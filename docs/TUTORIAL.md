# Auditing Multi-Target QNX 8.0 Builds, IFS Images, and 7.1→8.0 Migrations on Linux Without Hardware

**Lab question:** Did the controller lose a component when the team added AArch64? In about ten minutes you will isolate a missing source file, test a single change, and separate configuration differences from questions that require a target. You inspect the *inputs* to an image build, not the binary IFS. The examples are original synthetic fragments, not a buildable application or a board support package.

## 1. Establish a control

Use Linux, Python 3.10 or later and the repository root. No SDK needed. These shell commands use the checkout directly; for a console script see the [README](../README.md).

```bash
export PYTHONPATH="$PWD/src"
python3 -m qnx8_matrix examples/identical_parity --fail-on warning
```

Expect two profiles, one unit each, and no findings. This means the recorded settings agree. It does **not** tell you whether either profile is correct. Keep this control when changing CI runners.

## 2. Capture the failing comparison

```bash
python3 -m qnx8_matrix examples/robotics_controller --plain \
  --html out/report.html --sarif out/report.sarif --json out/report.json \
  --fail-on never
```

Expect four x86_64 units, three AArch64 units, three errors, thirteen warnings and seven notes. `never` lets the lab continue. Omit it to return 1 for these same findings. The command never launches the recorded compilers. Open `out/report.html` in your browser; no web server or network connection is needed.

In **Build parity**, select `error` and `aarch64le`. Expand `build.missing`. Why does the location point to the x86 database at line 48? The missing record has no location on AArch64. That line is the evidence that `src/telemetry.c` belongs to the other profile. Inspect the actual project's `target_sources()` and any architecture condition around it before deciding whether the omission is intentional.

Clear filters and search `control.cpp`. Read the `-V` row separately: `gcc_ntox86_64` versus `gcc_ntoaarch64le` is expected, not a reason to force both CPUs to match. The heatmap compares other settings. The rate changes from 100 to 50, the explicit stack-protector option is absent on one side, and C++ runtime and standard differ. `queue.cpp` still uses the original C++ profile on AArch64. Check whether those objects link together. The inspector cannot infer the final ABI or effective link properties from a compilation database.

## 3. Change one variable and measure the result

Work on a copy **outside** your checkout. Simulate the output of restoring the source in CMake. This exercise changes a synthetic database only; regenerate real databases from your build system instead.

```bash
lab=$(mktemp -d)
cp -R examples/robotics_controller "$lab/controller"
python3 - "$lab/controller" <<'PY'
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
arm = root / 'compile_commands_aarch64le.json'
rows = json.loads(arm.read_text())
x86 = json.loads((root / 'compile_commands_x86_64.json').read_text())
record = next(r for r in x86 if r['file'] == 'src/telemetry.c')
record['arguments'][1] = '-Vgcc_ntoaarch64le'
arm.write_text(json.dumps(rows + [record], indent=2))
PY
python3 -m qnx8_matrix "$lab/controller" --fail-on never --html out/after.html
```

Expect **two errors**. A new variant note is normal because the fourth source is now comparable. If the missing error persists, compare normalized `directory` + `file` paths, not just basenames.

## 4. Compare two image declarations

Back in the original report, open **IFS comparison**. The columns compare image revisions, independently of the compiler profiles. Both illustrative bootstrap fragments specify x86_64. The newer startup script no longer shows `slogger2 &`. Check whether another fragment or process manager launches it before adding a second instance.

At line 7 `on -u 0:0` explicitly selects the launch identity. At line 9 `uid=0 gid=0` declares *file ownership*; it does not launch the program. Review the required service identity with the system owner. Check `perms=0777` against image policy and decide how to pin `collector` permissions. Reconcile the duplicate `libc.so.6` and the one-sided `libtelemetry.so` with the runtime loader inventory. A textual diff cannot prove which libraries are used.

## 5. Trace an OS migration through the code

In **Migration checklist** search `receive`. `src/control.cpp:3` stores a receive ID in `int`. QNX OS 8.0 uses signed 64-bit `rcvid_t`. A local change alone leaves the function's return type too narrow. Review the whole chain, including any saved IDs, comparisons, replies and wire formats. For a QNX 8-only source, the shape of that change is:

```cpp
#include <sys/neutrino.h>
rcvid_t next(int channel) {
    return MsgReceive(channel, nullptr, 0, nullptr);
}
```

This illustrates types, not a complete message loop. The scanner is lexical; it cannot check callers. Mark Reviewed only after that review. Checkmarks last for this page session. Next review the `sizeof(long)` record width and the removed `itoa` declaration. `syslog` is a logging-plan note, not a claim of removal. See [primary sources](REFERENCES.md).

## 6. Bring your own build (optional, licensed SDP required to generate it)

On a configured development host, source your installation's environment script. Verify `QNX_HOST`, `QNX_TARGET` and `qcc -V`. Do not change `QNX_CONFIGURATION_EXCLUSIVE` just to select a target. If your team already has two compilation databases from the same checkout you can skip generation and inspect them without the SDK.

Example starting point for `qnx.cmake` (adapt to your SDK and BSP):

```cmake
set(CMAKE_SYSTEM_NAME QNX)
if(NOT DEFINED ENV{QNX_TARGET} OR NOT DEFINED ENV{QNX_HOST})
  message(FATAL_ERROR "Load the QNX SDP environment first")
endif()
set(CMAKE_SYSROOT "$ENV{QNX_TARGET}")
set(CMAKE_SYSTEM_PROCESSOR aarch64le)
set(CMAKE_C_COMPILER qcc)
set(CMAKE_CXX_COMPILER q++)
set(CMAKE_C_COMPILER_TARGET gcc_ntoaarch64le)
set(CMAKE_CXX_COMPILER_TARGET gcc_ntoaarch64le)
```

Use a second toolchain file with `x86_64` and `gcc_ntox86_64`. In your own project with Ninja installed:

```bash
cmake -S . -B build/arm -G Ninja -DCMAKE_TOOLCHAIN_FILE="$PWD/qnx.cmake" -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
cmake -S . -B build/x86 -G Ninja -DCMAKE_TOOLCHAIN_FILE="$PWD/qnx-x86.cmake" -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
python3 -m qnx8_matrix --target x86=build/x86 --target arm=build/arm \
  --source src --ifs images/old.build --ifs images/new.build \
  --fail-on warning --sarif out/review.sarif --html out/review.html
```

Replace paths; omit optional inputs you don't have. Inspect the generated `-V` strings. CMake guards may live in a separate toolchain, so local absence is only a note. The first supplied target containing each source is the reference. For CI, keep relative paths from checkout root. On an eligible GitHub repository with Code Scanning enabled, grant `security-events: write` to the appropriate trusted job and add this step after the real scan:

```yaml
- uses: github/codeql-action/upload-sarif@v4
  if: always() && hashFiles('out/review.sarif') != ''
  with:
    sarif_file: out/review.sarif
```

The bundled workflow archives examples instead of publishing planted findings as project alerts. Check reports for private paths, macros and image text before uploading.

## Where static evidence stops

- UTF-8 inputs, POSIX quoting, one command per normalized source per target. Split duplicate configurations first. Response files, environment substitutions, compiler wrappers with dynamic arguments and full linker semantics are not resolved. Include paths are compared as written.
- The line-oriented mkifs subset handles common attributes and multiline blocks with closing braces on separate lines. It does not expand includes, macros, patches or external script contents. Symbolic modes are not evaluated. File-wide absence notes point at line 1.
- C/C++ and CMake hints use patterns, not an AST or the CMake evaluator. Expect misses in macros and multiline constructs and false positives in literals. They are migration prompts, not a vulnerability scanner.
- Before deployment, build with the licensed SDK, verify actual compile/link settings, generate the BSP-specific IFS, and confirm boot, logging, identity, IPC and controller behavior on an appropriate runtime target. None of those steps are simulated here.
