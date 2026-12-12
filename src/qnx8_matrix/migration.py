"""Migration hints, not a preprocessor or type checker."""

import re
from pathlib import Path
from . import finding

COMMON = [
    (
        "legacy",
        r"(?i)\b(?:armv7\w*|gcc_ntoarmv7\w*|ntoarmv7\w*)\b|-m32\b",
        "warning",
        "Select a supported target, e.g. -Vgcc_ntoaarch64le.",
    ),
    (
        "sdk",
        r'(?i)/[^\s";]*qnx(?:710|7\.1)\b',
        "warning",
        "Use the configured QNX_TARGET and QNX_HOST, not a fixed SDK path.",
    ),
]
SOURCE = [
    (
        "receive",
        r"\bint\s+\w+\s*=\s*MsgReceivev?(?:_r)?\s*\(",
        "error",
        "Use rcvid_t for MsgReceive results and saved IDs; review serialization.",
    ),
    (
        "conversion",
        r"\b(?:itoa|ltoa|lltoa|ultoa|ulltoa|utoa)\s*\(",
        "warning",
        'Removed from stdlib.h. For decimal int: snprintf(buf, sizeof buf, "%d", value); check the return value.',
    ),
    (
        "allocation",
        r"\b_s(?:malloc|calloc|realloc|free)\s*\(",
        "error",
        "Port the removed allocator family together to malloc/calloc/realloc/free; check signatures.",
    ),
    (
        "width",
        r"\bsizeof\s*\(\s*(?:unsigned\s+)?long\s*\)",
        "warning",
        "Use uint32_t or uint64_t for fixed-width fields; review byte order.",
    ),
    (
        "pointer",
        r"\(\s*(?:void|char|int|\w+_t)\s*\*\s*\)\s*(?:\d|\(\s*(?:unsigned\s+)?int\s*\)|(?:addr|id|index)\b)",
        "warning",
        "Review cast types. Use uintptr_t for a pointer round trip, not int.",
    ),
    (
        "logging",
        r"\b(?:syslog|slogf)\s*\(",
        "note",
        "Review the logging plan with slogger2; syslog is not flagged as removed.",
    ),
]


def scan(root):
    root = Path(root)
    issues = []
    if not root.is_dir():
        raise ValueError(f"not a directory: {root}")
    for path in sorted(root.rglob("*")):
        cmake = path.name == "CMakeLists.txt" or path.suffix == ".cmake"
        if (
            path.is_symlink()
            or not path.is_file()
            or not (
                cmake
                or path.suffix.lower()
                in (".c", ".h", ".cc", ".cpp", ".hpp", ".cxx", ".hxx")
            )
        ):
            continue
        text = path.read_text(encoding="utf8")
        if cmake:
            text = re.sub(r"#.*", "", text)
            for rule, pattern, fix in [
                (
                    "system",
                    r'(?i)\bset\s*\(\s*CMAKE_SYSTEM_NAME\s+"?QNX\b',
                    "Set in the toolchain before project(): set(CMAKE_SYSTEM_NAME QNX)",
                ),
                (
                    "target",
                    r"(?i)if\s*\([^)]*\bQNX_TARGET\b",
                    "Guard the toolchain with if(NOT DEFINED ENV{QNX_TARGET}) and message(FATAL_ERROR ...) before setting the sysroot.",
                ),
            ]:
                if not re.search(pattern, text):
                    issues.append(
                        finding(
                            "migration." + rule,
                            "note",
                            "source",
                            path,
                            1,
                            "Not seen locally: "
                            + rule
                            + " configuration (may be external)",
                            fix,
                        )
                    )
        else:
            text = re.sub(
                r"//[^\n]*|/\*.*?\*/",
                lambda m: "\n" * m[0].count("\n"),
                text,
                flags=re.S,
            )
        for n, line in enumerate(text.splitlines(), 1):
            for rule, pattern, level, fix in COMMON + ([] if cmake else SOURCE):
                if match := re.search(pattern, line):
                    issues.append(
                        finding(
                            "migration." + rule,
                            level,
                            "source",
                            path,
                            n,
                            "Review " + match[0],
                            fix,
                        )
                    )
    return issues
