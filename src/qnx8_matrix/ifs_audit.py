"""A line-based mkifs subset: declarations, bootstrap and startup script."""

import re
import shlex
from pathlib import Path
from difflib import SequenceMatcher
from . import finding


def parse(text):
    defaults = {}
    block = None
    entries = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if block and line == "}":
            block = None
            continue
        if block == "inline":
            continue
        attrs = {} if block else defaults.copy()
        while line.startswith("["):
            head, sep, line = line[1:].partition("]")
            if not sep:
                raise ValueError(f"line {n}: unclosed attribute")
            for token in shlex.split(head):
                key, _, value = token.partition("=")
                attrs[key.lstrip("+-")] = value or not token.startswith("-")
            line = line.strip()
        if not line or line.startswith("#"):
            if not block:
                defaults = attrs
            continue
        if block:
            words = shlex.split(line, comments=True)
            while words and re.match(r"^\w+=", words[0]):
                words.pop(0)
            if words:
                entries.append(
                    dict(
                        kind=block,
                        name=Path(words[0]).name,
                        words=words,
                        attrs=attrs,
                        line=n,
                    )
                )
            continue
        body = " ".join(shlex.split(line, comments=True))
        name, _, host = body.partition("=")
        name = name.strip()
        host = host.strip() or name
        kind = "library" if re.search(r"\.so(?:\.\d+)*$", name) else "file"
        if host == "{":
            block = (
                "startup"
                if attrs.get("script")
                else (
                    "bootstrap"
                    if "virtual" in attrs or "physical" in attrs
                    else "inline"
                )
            )
            kind = block + "-file"
        entries.append(dict(kind=kind, name=name, host=host, attrs=attrs, line=n))
    if block:
        raise ValueError("unclosed inline file")
    return entries


def audit(path):
    path = Path(path)
    text = path.read_text(encoding="utf8")
    entries = parse(text)
    issues = []
    libs = set()
    boot = logger = False

    def add(rule, level, line, msg, fix):
        issues.append(finding("ifs." + rule, level, path.stem, path, line, msg, fix))

    for e in entries:
        name, n, k, a = e["name"], e["line"], e["kind"], e["attrs"]
        if k == "bootstrap":
            boot |= name.startswith("procnto-smp")
            continue
        if k == "startup":
            words = e["words"]
            logger |= name == "slogger2" or (
                name == "on" and any(Path(w).name == "slogger2" for w in words)
            )
            if name == "on" and re.search(
                r"(?:^|\s)-u\s*(?:0+|root)(?=[:\s]|$)", " ".join(words)
            ):
                add(
                    "identity",
                    "warning",
                    n,
                    "Explicit root launch: " + " ".join(words),
                    "Review required abilities and test a dedicated service identity with on -u.",
                )
            continue
        if k == "library":
            if name in libs:
                add(
                    "duplicate",
                    "warning",
                    n,
                    f"Repeated library destination: {name}",
                    "Reconcile library mappings before mkifs.",
                )
            libs.add(name)
        mode = str(a.get("perms", ""))
        if re.fullmatch("[0-7]{3,5}", mode):
            if int(mode, 8) & 2:
                add(
                    "mode",
                    "error",
                    n,
                    f"{name}: perms={mode} permits other writes",
                    "Set explicit project-approved file permissions.",
                )
        elif k in ("file", "startup-file") and a.get("type", "file") == "file":
            add(
                "pin",
                "warning",
                n,
                f"{name}: no fixed numeric mode",
                "Check host inheritance and pin perms per image policy.",
            )
    if not boot:
        add(
            "bootstrap",
            "warning",
            1,
            "No procnto-smp seen in bootstrap",
            "Inspect BSP bootstrap and included fragments.",
        )
    if not logger:
        add(
            "logging",
            "warning",
            1,
            "No slogger2 startup seen",
            "Verify logging plan and external launch scripts.",
        )
    return dict(path=str(path), entries=entries, lines=text.splitlines()), issues


def diff(a, b):
    left, right = a["lines"], b["lines"]
    rows = []
    for tag, i, j, k, l in SequenceMatcher(
        None, left, right, autojunk=False
    ).get_opcodes():
        for t in range(max(j - i, l - k)):
            rows.append(
                [
                    tag,
                    i + t + 1 if i + t < j else None,
                    left[i + t] if i + t < j else "",
                    k + t + 1 if k + t < l else None,
                    right[k + t] if k + t < l else "",
                ]
            )
    return rows
