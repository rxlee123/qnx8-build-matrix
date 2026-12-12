import json
from pathlib import Path
from urllib.parse import quote


def summary(report, color=False):
    out = [
        "QNX8 Matrix   /   static host analysis",
        "Target              Units   Variants",
    ]
    for name, groups in report["build"]["groups"].items():
        out.append(f"{name:19} {sum(map(len,groups.values())):5}   {', '.join(groups)}")
    levels = {"error": 31, "warning": 33, "note": 36}
    findings = report["findings"]
    out.append(
        "   ".join(f"{sum(f['severity']==s for f in findings)} {s}(s)" for s in levels)
    )
    for f in findings:
        s = f["severity"]
        label = f"{s:7}"
        if color:
            label = f"\033[{levels[s]}m{label}\033[0m"
        out.append(
            f"{label} {f['target']}  {f['rule']}  {f['file']}:{f['line']}\n        {f['message']}"
        )
    return "\n".join(out)


def sarif(report):
    results = []
    rules = {}
    for f in report["findings"]:
        rule = f["rule"]
        rules[rule] = {"id": rule, "help": {"text": f["fix"]}}
        location = {
            "artifactLocation": {"uri": quote(f["file"])},
            "region": {"startLine": f["line"]},
        }
        results.append(
            dict(
                ruleId=rule,
                level=f["severity"],
                message={"text": f"[{f['target']}] {f['message']} — {f['fix']}"},
                locations=[{"physicalLocation": location}],
            )
        )
    driver = dict(name="qnx8-matrix", rules=list(rules.values()))
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [dict(tool={"driver": driver}, results=results)],
    }


def render(report, fmt):
    if fmt == "html":
        payload = json.dumps(report).replace("<", r"\u003c")
        return (
            Path(__file__)
            .with_name("dashboard.html")
            .read_text(encoding="utf8")
            .replace("/*DATA*/", payload)
        )
    return json.dumps(sarif(report) if fmt == "sarif" else report, indent=2) + "\n"
