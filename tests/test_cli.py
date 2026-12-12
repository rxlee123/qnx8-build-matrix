import os, json, sys, subprocess
from pathlib import Path
import pytest
from qnx8_matrix.__main__ import main, inspect
from qnx8_matrix.reporters import render, summary, sarif

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples/robotics_controller"
CLEAN = ROOT / "examples/identical_parity"


@pytest.fixture
def report():
    return inspect(DEMO, [], [], None)


@pytest.mark.parametrize(
    "path,level,expected",
    [
        (DEMO, "error", 1),
        (DEMO, "warning", 1),
        (DEMO, "never", 0),
        (CLEAN, "warning", 0),
    ],
)
def test_exit(path, level, expected):
    assert main([str(path), "--fail-on", level]) == expected


def test_bad_input(tmp_path):
    with pytest.raises(SystemExit) as err:
        main([str(tmp_path)])
    assert err.value.code == 2


def test_warning_only(tmp_path):
    a, b = sorted(CLEAN.glob("*.json"))
    p = tmp_path / "other.json"
    p.write_text(b.read_text().replace("-O2", "-O3"))
    args = ["--target", f"a={a}", "--target", f"b={p}"]
    assert main(args) == 0
    assert main(args + ["--fail-on", "warning"]) == 1


def test_planted(report):
    expected = {
        "build.missing": 48,
        "build.variant": 31,
        "build.hardening": 16,
        "build.macros": 16,
        "build.abi": 16,
        "ifs.identity": 7,
        "ifs.mode": 9,
        "ifs.logging": 1,
        "ifs.pin": 12,
        "ifs.duplicate": 11,
        "ifs.library": 12,
        "migration.system": 1,
        "migration.target": 1,
        "migration.sdk": 2,
        "migration.legacy": 3,
        "migration.receive": 3,
        "migration.width": 1,
        "migration.conversion": 4,
        "migration.logging": 5,
    }
    assert {x["rule"]: x["line"] for x in report["findings"]} == expected
    f = next(x for x in report["findings"] if x["rule"] == "build.missing")
    assert "src/telemetry.c" in f["message"] and f["target"] == "aarch64le"


def test_sarif(report):
    data = sarif(report)
    assert data["version"] == "2.1.0"
    (run,) = data["runs"]
    assert len(run["results"]) == len(report["findings"])
    for r in run["results"]:
        assert r["ruleId"] in {rule["id"] for rule in run["tool"]["driver"]["rules"]}
        assert r["locations"][0]["physicalLocation"]["region"]["startLine"] >= 1


def test_sarif_schema(report):
    schema = os.getenv("SARIF_SCHEMA")
    if schema:
        import jsonschema

        jsonschema.validate(sarif(report), json.loads(Path(schema).read_text()))
    else:
        assert sarif(report)["$schema"].endswith("sarif-2.1.0.json")


def test_offline_html(report):
    report["findings"][0]["message"] = "</script><img>"
    html = render(report, "html")
    assert (
        html.count("</script>") == 1
        and 'src="https:' not in html
        and "/*DATA*/" not in html
        and "Migration checklist" in html
    )


def test_plain(report):
    assert "\033" not in summary(report) and "\033" in summary(report, True)


def test_fresh_directory(tmp_path):
    formats = ["html", "json", "sarif"]
    args = [sys.executable, "-m", "qnx8_matrix", str(DEMO), "--plain"]
    for f in formats:
        args.extend(["--" + f, "out/report." + f])
    result = subprocess.run(
        args,
        cwd=tmp_path,
        env=dict(os.environ, PYTHONPATH=str(ROOT / "src")),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1 and "src/telemetry.c" in result.stdout
    data = json.loads((tmp_path / "out/report.json").read_text())
    assert len(data["images"]) == 2 and data["diff"]
    assert json.loads((tmp_path / "out/report.sarif").read_text()) == sarif(data)
    assert (tmp_path / "out/report.html").read_text() == render(data, "html")
