import argparse
import sys
from pathlib import Path
from . import matrix, migration, ifs_audit, reporters, finding


def inspect(root, targets, images, source):
    if root:
        for p in sorted(root.glob("compile_commands_*.json"), reverse=True):
            targets.append(p.stem[17:] + "=" + str(p))
        images.extend(sorted(root.glob("*.build")))
        source = source or root
    paths = {}
    for item in targets:
        label, sep, path = item.partition("=")
        if not sep or not label or label in paths:
            raise ValueError("use unique --target NAME=PATH")
        p = Path(path)
        paths[label] = p / "compile_commands.json" if p.is_dir() else p
    if len(paths) < 2:
        raise ValueError("supply at least two compilation databases")
    if len(images) > 2:
        raise ValueError("choose at most two .build files")
    build, findings = matrix.analyze(paths)
    ifs = []
    diff = []
    for p in images:
        image, issues = ifs_audit.audit(p)
        ifs.append(image)
        findings.extend(issues)
    if len(ifs) == 2:
        diff = ifs_audit.diff(*ifs)
        libs = [
            {e["name"]: e["line"] for e in i["entries"] if e["kind"] == "library"}
            for i in ifs
        ]
        for i in range(2):
            for name in sorted(libs[i].keys() - libs[1 - i].keys()):
                findings.append(
                    finding(
                        "ifs.library",
                        "note",
                        images[i].stem,
                        images[i],
                        libs[i][name],
                        f"{name} listed only here",
                        "Check loader dependencies on each target.",
                    )
                )
    if source:
        findings.extend(migration.scan(source))
    return dict(build=build, images=ifs, diff=diff, findings=findings)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="qnx8-matrix",
        description="Compare QNX build inputs without running a compiler.",
    )
    parser.add_argument(
        "root",
        type=Path,
        nargs="?",
        help="discover compile_commands_*.json, *.build and sources",
    )
    parser.add_argument("--target", action="append", default=[], metavar="NAME=PATH")
    parser.add_argument("--ifs", action="append", default=[], type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument(
        "--fail-on", choices=["error", "warning", "never"], default="error"
    )
    parser.add_argument("--plain", action="store_true")
    for fmt in ["json", "html", "sarif"]:
        parser.add_argument("--" + fmt, type=Path)
    a = parser.parse_args(argv)
    try:
        report = inspect(a.root, a.target, a.ifs, a.source)
        print(reporters.summary(report, sys.stdout.isatty() and not a.plain))
        for fmt in ["json", "html", "sarif"]:
            if dest := getattr(a, fmt):
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(reporters.render(report, fmt), encoding="utf8")
    except (OSError, ValueError) as e:
        parser.error(str(e))
    levels = {"never": (), "error": ("error",), "warning": ("warning", "error")}
    return int(any(f["severity"] in levels[a.fail_on] for f in report["findings"]))


if __name__ == "__main__":
    sys.exit(main())
