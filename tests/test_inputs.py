import pytest
from qnx8_matrix import ifs_audit as ifs, migration


def audit(tmp, text):
    p = tmp / "test.build"
    p.write_text(text)
    return {r["rule"]: r["line"] for r in ifs.audit(p)[1]}


@pytest.mark.parametrize(
    "mode,bad",
    [
        ("0777", True),
        ("0666", True),
        ("0755", False),
        ("644", False),
        ("0002", True),
        ("1777", True),
        ("0770", False),
    ],
)
def test_permission(tmp_path, mode, bad):
    assert ("ifs.mode" in audit(tmp_path, f"[perms={mode}] service")) == bad


def test_defaults():
    a, b = ifs.parse('[uid=1 gid=2 search="/a:/b"]\n[uid=0] bin/foo = host\nlib.so.5')
    assert a["attrs"]["uid"] == "0" and a["host"] == "host"
    assert b["attrs"] == dict(uid="1", gid="2", search="/a:/b")
    assert b["kind"] == "library"


def test_owner_not_process(tmp_path):
    result = audit(tmp_path, "[uid=0] service")
    assert "ifs.identity" not in result and result["ifs.pin"] == 1


@pytest.mark.parametrize(
    "cmd,root",
    [
        ("on -u root app", True),
        ("on -u0:0 app", True),
        ("on -u 12 app", False),
        ("app -u 0", False),
    ],
)
def test_launch(tmp_path, cmd, root):
    assert (
        "ifs.identity" in audit(tmp_path, "[+script] s = {\n" + cmd + "\n}")
    ) == root


def test_boot(tmp_path):
    text = "[virtual=x86_64,bios] b={\nPATH=/proc/boot procnto-smp-instr\n}\n[+script perms=0555] s={\nslogger2 &\n}"
    assert audit(tmp_path, text) == {}


def test_no_false_start(tmp_path):
    result = audit(tmp_path, "# slogger2 &\nprocnto-smp\nslogger2")
    assert "ifs.bootstrap" in result and "ifs.logging" in result


def test_duplicate(tmp_path):
    assert audit(tmp_path, "lib.so.2\nlib.so.2")["ifs.duplicate"] == 2


@pytest.mark.parametrize("invalid", ["[+script] s={", "[uid=2 foo"])
def test_parse_error(invalid):
    with pytest.raises(ValueError):
        ifs.parse(invalid)


def test_diff():
    assert ifs.diff({"lines": ["a", "b"]}, {"lines": ["a", "c", "d"]}) == [
        ["equal", 1, "a", 1, "a"],
        ["replace", 2, "b", 2, "c"],
        ["replace", None, "", 3, "d"],
    ]


@pytest.mark.parametrize(
    "code,rule",
    [
        ("int r = MsgReceive(c, p, n, 0);", "receive"),
        ("unsigned size=sizeof(long);", "width"),
        ("char *p=(char *)addr;", "pointer"),
        ("syslog(x,y);", "logging"),
        ("slogf(a,b);", "logging"),
        ("itoa(x,b,10);", "conversion"),
        ("_smalloc(4);", "allocation"),
        ('"/usr/qnx710"', "sdk"),
        ("gcc_ntoarmv7le", "legacy"),
        ("-m32", "legacy"),
    ],
)
def test_scan(tmp_path, code, rule):
    (tmp_path / "unit.cpp").write_text("/* itoa(\n */\n" + code)
    (f,) = migration.scan(tmp_path)
    assert f["rule"] == "migration." + rule and f["line"] == 3 and f["fix"]


def test_cmake(tmp_path):
    p = tmp_path / "CMakeLists.txt"
    p.write_text("# set(CMAKE_SYSTEM_NAME QNX)")
    assert len(migration.scan(tmp_path)) == 2
    p.write_text("set(CMAKE_SYSTEM_NAME QNX)\nif(NOT DEFINED ENV{QNX_TARGET})\nendif()")
    assert not migration.scan(tmp_path)


def test_modern(tmp_path):
    (tmp_path / "a.c").write_text("rcvid_t r = MsgReceive(c,p,n,0); // sizeof(long)")
    assert not migration.scan(tmp_path)
