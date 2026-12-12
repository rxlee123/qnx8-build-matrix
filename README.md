# QNX8 Build & Migration Matrix Inspector

Why does the AArch64 profile omit telemetry when the x86_64 profile includes it? Compare translation units, mkifs inputs and QNX 7.1 → 8.0 migration evidence **before booking target time**.

`qnx8-matrix` is an independent MIT-licensed Python 3.10+ Linux host tool. No runtime dependencies, SDK, network or emulator required for inspection. Never executes compiler commands. [Hands-on tutorial](docs/TUTORIAL.md) · [Technical sources](docs/REFERENCES.md) · [Example JSON](demo_outputs/report.json)

```bash
# From this repository root, no installation needed
PYTHONPATH=src python3 -m qnx8_matrix examples/robotics_controller \
  --json report.json --sarif report.sarif --html report.html --fail-on never
# Or install the command in a virtual environment
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
qnx8-matrix examples/identical_parity --fail-on warning
```

Open `report.html` locally with JavaScript enabled. Switch from the parity table to the numbered IFS diff or migration checklist. Search, select a severity and target, and expand a row for guidance. The synthetic robotics example reports **3 errors, 13 warnings, 7 notes**; the control reports none. Download [the prebuilt dashboard](demo_outputs/report.html) rather than using a repository's source preview.

```bash
qnx8-matrix --target x86=build/x86 --target arm=build/arm/compile_commands.json \
  --ifs old.build --ifs new.build --source src --sarif out/matrix.sarif --plain
```

Supply two or more named databases or CMake build directories. Add zero to two image inputs and an optional source directory. The positional shortcut discovers `compile_commands_NAME.json` in reverse filename order, up to two `*.build` files in ascending order and source files recursively. Name targets explicitly to set baseline order. Exit **0** below policy, **1** for findings at or above `--fail-on error` (default) or `warning`, **2** for input/usage failures. `never` keeps findings informational for the exit status, not the report. Reports are written before policy evaluation.

The tool compares declared options, not effective compiler defaults, linked binaries or running systems. It does not certify images or find vulnerabilities. Report files may contain full buildfile text, paths and defines; review before sharing. Examples are original, deliberately synthetic host inputs, not bootable images or hardware results.

## Development

```bash
python -m pip install pytest jsonschema
curl -fsSL https://json.schemastore.org/sarif-2.1.0.json -o schema.json
SARIF_SCHEMA=schema.json pytest -q
```

The schema file enables full validation in addition to structural tests. CI runs the suite and compares all three deterministic demo artifacts. See the tutorial for input limits and optional GitHub Code Scanning integration.
