"""Compare ordered compiler evidence, never execute the command text."""

import json
import os
import re
import shlex
from pathlib import Path
from . import finding

DRIVER = re.compile(r"(qcc|q\+\+|nto[\w-]+-g(?:cc|\+\+))$")
OPTIONS = {
    "-isystem": "includes",
    "-I": "includes",
    "-L": "libraries",
    "-l": "libraries",
    "-D": "macros",
    "-U": "macros",
    "-V": "variant",
    "-Y": "runtime",
    "-std=": "standard",
    "-stdlib=": "runtime",
}


def parse(command):
    words = shlex.split(command) if isinstance(command, str) else command
    if not isinstance(words, list) or not all(isinstance(w, str) for w in words):
        raise ValueError("expected string arguments")
    for i, w in enumerate(words):
        driver = Path(w).name
        if DRIVER.fullmatch(driver):
            break
    else:
        raise ValueError("expected qcc, q++ or nto*-gcc/g++")
    cpp = driver.endswith("++")
    out = dict(
        driver=driver,
        variant=driver.split("-")[0] if driver.startswith("nto") else "implicit",
        language="C++" if cpp else "C",
        runtime="",
        standard="",
        macros=[],
        includes=[],
        libraries=[],
        optimization=[],
        hardening=[],
        flags=[],
    )
    args = []
    for w in words[i + 1 :]:
        if w.startswith(("-Wc,", "-Wl,")):
            args.extend(w[4:].split(","))
        else:
            args.append(w)
    it = iter(args)

    def operand():
        try:
            return next(it)
        except StopIteration:
            raise ValueError("missing compiler option argument") from None

    for w in it:
        if w in ("-o", "-MF", "-MT", "-MQ"):
            operand()
            continue
        if w.startswith(("-o", "-MF", "-MT", "-MQ")) or w in (
            "-c",
            "-MD",
            "-MMD",
            "-MP",
        ):
            continue
        if w in ("-lang-c", "-lang-c++"):
            out["language"] = w[6:].upper()
            continue
        for prefix, key in OPTIONS.items():
            if w.startswith(prefix):
                v = w[len(prefix) :] or operand()
                if isinstance(out[key], list):
                    out[key].append(prefix + v)
                else:
                    out[key] = v
                if key == "macros" and v.split("=")[0] == "_FORTIFY_SOURCE":
                    out["hardening"].append(prefix + v)
                break
        else:
            if w.startswith("-O"):
                out["optimization"].append(w)
            elif w == "-z":
                opt = operand()
                out[
                    (
                        "hardening"
                        if opt in ("relro", "norelro", "now", "lazy")
                        else "flags"
                    )
                ].append("-z " + opt)
            elif re.match(
                r"^-(?:f(?:no-)?stack-protector|(?:f)?(?:no-)?pie$)", w, re.I
            ):
                out["hardening"].append(w)
            elif w.startswith(("-", "@")):
                out["flags"].append(w)
    arch = re.search("aarch64le|x86_64|armv7le", out["variant"])
    out["architecture"] = arch[0] if arch else "unknown"
    if not out["runtime"] and out["variant"].endswith(("_cxx", "_gpp")):
        out["runtime"] = out["variant"][-4:]
    out["runtime"] = {"libc++": "_cxx", "libstdc++": "_gpp"}.get(
        out["runtime"], out["runtime"]
    )
    return out


def load(path):
    text = Path(path).read_text(encoding="utf-8-sig")
    rows = json.loads(text)
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{path}: expected nonempty array")
    result = {}
    pos = text.index("[") + 1
    decoder = json.JSONDecoder()
    line = 1
    for row in rows:
        start = text.index("{", pos) if isinstance(row, dict) else pos
        line += text.count("\n", pos, start)
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("file"), str)
            or not row["file"]
        ):
            raise ValueError(f"{path}:{line}: missing file")
        directory = row.get("directory", "")
        if not isinstance(directory, str):
            raise ValueError("invalid directory")
        file = os.path.normpath(os.path.join(directory, row["file"]))
        if file in result:
            raise ValueError(f"{path}: duplicate {file}; split configurations first")
        try:
            flags = parse(row.get("arguments", row.get("command")))
        except ValueError as e:
            raise ValueError(f"{path}:{line}: {e}") from e
        result[file] = dict(flags, line=line)
        _, pos = decoder.raw_decode(text, start)
        line += text.count("\n", start, pos)
    return result


FIX = {
    "variant": "Compare qcc -V with the intended toolchain target.",
    "macros": "Align target_compile_definitions and undefines.",
    "includes": "Compare target_include_directories in search order.",
    "libraries": "Check target_link_libraries and library search order.",
    "hardening": "Compare explicit build policy and verify the final link separately.",
    "optimization": "Confirm CMAKE_BUILD_TYPE and optimization policy.",
    "flags": "Compare target_compile_options and driver selection.",
    "abi": "Check C++ language, -Y_cxx and -std=gnu++17 across linked objects.",
}


def analyze(paths):
    units = {name: load(p) for name, p in paths.items()}
    issues = []
    groups = {}
    files = sorted(set().union(*units.values()))
    for name, db in units.items():
        groups[name] = {}
        abis = {}
        for file, r in db.items():
            groups[name].setdefault(r["variant"], []).append(file)
            if r["language"] == "C++":
                sig = (r["runtime"] or "_cxx", r["standard"] or "gnu++17")
                abis.setdefault(sig, file)
        for sig, file in list(abis.items())[1:]:
            issues.append(
                finding(
                    "build.abi",
                    "warning",
                    name,
                    paths[name],
                    db[file]["line"],
                    f"{file}: mixed C++ profiles {next(iter(abis))} vs {sig}",
                    FIX["abi"],
                )
            )
        if len(groups[name]) > 1:
            issues.append(
                finding(
                    "build.mixed",
                    "warning",
                    name,
                    paths[name],
                    1,
                    "Multiple variants: " + ", ".join(groups[name]),
                    FIX["variant"],
                )
            )
    for file in files:
        base = next(n for n in units if file in units[n])
        ref = units[base][file]
        for name, db in units.items():
            if file not in db:
                issues.append(
                    finding(
                        "build.missing",
                        "error",
                        name,
                        paths[base],
                        ref["line"],
                        f"{file}: absent in {name}; present in {base}",
                        "Check target_sources and regenerate compile_commands.json.",
                    )
                )
                continue
            if name == base:
                continue
            row = db[file]
            for key in ref:
                if key in ("line", "architecture") or ref[key] == row[key]:
                    continue
                rule = (
                    "abi"
                    if key in ("runtime", "language", "standard")
                    else "flags" if key == "driver" else key
                )
                severity = (
                    "note"
                    if rule == "variant"
                    and row["architecture"] != ref["architecture"]
                    and "unknown" not in (row["architecture"], ref["architecture"])
                    else "warning"
                )
                issues.append(
                    finding(
                        "build." + rule,
                        severity,
                        name,
                        paths[name],
                        row["line"],
                        f"{file}: {key} ({base} → {name}) {ref[key] or 'implicit'} → {row[key] or 'implicit'}",
                        FIX[rule],
                    )
                )
    return dict(files=files, units=units, groups=groups), issues
