import json
import pytest
from qnx8_matrix.matrix import parse, load, analyze


@pytest.mark.parametrize(
    "command,key,value",
    [
        ("qcc -Vgcc_ntox86_64", "architecture", "x86_64"),
        ("qcc -V12.0,gcc_ntoaarch64le", "variant", "12.0,gcc_ntoaarch64le"),
        ("qcc -V gcc_ntoaarch64le_cxx", "runtime", "_cxx"),
        ("q++ -Vgcc_ntox86_64_gpp", "runtime", "_gpp"),
        ("ccache /sdk/bin/q++", "language", "C++"),
        ("ntox86_64-gcc -Wall", "architecture", "x86_64"),
        ("ntoaarch64-g++", "language", "C++"),
        ("qcc -lang-c++", "language", "C++"),
        ("q++ -lang-c", "language", "C"),
        ("q++ -Y _gpp", "runtime", "_gpp"),
        ("q++ -stdlib=libc++", "runtime", "_cxx"),
        ("q++ -std=c++20", "standard", "c++20"),
        ('qcc -I "my dir" -isystem sys', "includes", ["-Imy dir", "-isystemsys"]),
        ("qcc -D X=4 -UX", "macros", ["-DX=4", "-UX"]),
        ("qcc -L a -lfoo", "libraries", ["-La", "-lfoo"]),
        ("qcc -Wc,-O2,-Wall", "optimization", ["-O2"]),
        ("qcc -Wl,-z,relro,-z,now", "hardening", ["-z relro", "-z now"]),
        ("qcc -pie -fPIE", "hardening", ["-pie", "-fPIE"]),
        ("qcc -D_FORTIFY_SOURCE=2", "hardening", ["-D_FORTIFY_SOURCE=2"]),
        ("qcc -Wc,-fstack-protector-strong", "hardening", ["-fstack-protector-strong"]),
        ("qcc -o xyz.o -MF a.d -c a.c -Wall", "flags", ["-Wall"]),
        ("qcc -fno-stack-protector", "hardening", ["-fno-stack-protector"]),
    ],
)
def test_command(command, key, value):
    assert parse(command)[key] == value


@pytest.mark.parametrize(
    "invalid",
    ["gcc x.c", "qcc -V", "qcc -I", "qcc -o", "qcc -z", 'qcc "oops', None, [4]],
)
def test_malformed(invalid):
    with pytest.raises(ValueError):
        parse(invalid)


def db(tmp, name, cmd="qcc", file="src/a.c"):
    path = tmp / name
    path.write_text(
        json.dumps(
            [dict(directory="/project/build", file="../" + file, command=cmd)], indent=2
        )
    )
    return path


@pytest.mark.parametrize(
    "opt,rule",
    [
        ("-DNAME", "macros"),
        ("-UNAME", "macros"),
        ("-isystem x", "includes"),
        ("-O3", "optimization"),
        ("-Wall", "flags"),
        ("-Wl,-z,now", "hardening"),
        ("-lfoo", "libraries"),
        ("-Vgcc_ntox86_64", "variant"),
        ("-lang-c++", "abi"),
    ],
)
def test_changed(tmp_path, opt, rule):
    result, issues = analyze(
        {"a": db(tmp_path, "a"), "b": db(tmp_path, "b", "qcc " + opt)}
    )
    assert result["files"] == ["/project/src/a.c"]
    assert [i["rule"] for i in issues] == ["build." + rule]
    assert issues[0]["line"] == 2


def test_three_way(tmp_path):
    _, issues = analyze(
        {
            "a": db(tmp_path, "a"),
            "b": db(tmp_path, "b", file="lib/a.c"),
            "c": db(tmp_path, "c"),
        }
    )
    assert sorted(i["target"] for i in issues) == ["a", "b", "c"]


def test_repeated(tmp_path):
    p = db(tmp_path, "x")
    p.write_text(json.dumps(json.loads(p.read_text()) * 2))
    with pytest.raises(ValueError, match="duplicate"):
        load(p)


def test_arguments_win(tmp_path):
    p = db(tmp_path, "x")
    data = json.loads(p.read_text())
    data[0]["arguments"] = ["q++", "-Ifoo bar"]
    p.write_text(json.dumps(data))
    assert next(iter(load(p).values()))["includes"] == ["-Ifoo bar"]
