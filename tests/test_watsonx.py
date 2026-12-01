"""Pruebas del módulo watsonx con un cpdctl FALSO (no toca la red ni la cuenta real).

El script falso registra los argumentos y el contenido de la config en un log
para poder comprobar que la API key nunca viaja por argumentos ni se queda en disco.
"""
import stat
import tempfile
import textwrap
from pathlib import Path

import pytest

from app.core import watsonx

KEY = "K" * 44
PID = "11111111-2222-4333-8444-555555555555"

FAKE = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, os, sys
    args = sys.argv[1:]
    log = os.environ["FAKE_LOG"]
    with open(log, "a") as f:
        f.write(json.dumps(args) + "\\n")
    cfg = args[args.index("--cpd-config") + 1]
    rest = args[2:]
    state = os.environ["FAKE_STATE"]            # archivo con los tabledefs "existentes"
    mode = os.environ.get("FAKE_MODE", "ok")
    if rest[:2] == ["config", "user"]:
        keyfile = rest[rest.index("--apikey-file") + 1]
        open(cfg, "a").write("user=" + open(keyfile).read())   # simula guardar la credencial
        sys.exit(0)
    if rest[:2] == ["config", "profile"]:
        open(cfg, "a").write("profile\\n"); sys.exit(0)
    if rest[:2] == ["dsjob", "list-tabledefs"]:
        if mode == "forbidden":
            print("...\\nError running dsjob: Finding Project:\\nForbidden"); sys.exit(1)
        if mode == "notfound":
            print("...\\nError running dsjob: Finding Project:\\nNot Found"); sys.exit(1)
        names = [l for l in open(state).read().split() if l]
        print("..."); [print(n) for n in names]
        print("\\nTotal: %d Table Definitions\\n\\nStatus code = 0" % len(names)); sys.exit(0)
    if rest[:2] == ["dsjob", "import-zip"]:
        import zipfile
        z = zipfile.ZipFile(rest[rest.index("--file-name") + 1])
        n = [x for x in z.namelist() if x.startswith("data_definition/")]
        existing = open(state).read().split()
        names = [x.split("/")[1][:-5] for x in n]
        conflict = rest[rest.index("--conflict-resolution") + 1]
        if mode == "importfail":
            print("... Project import status: failed, total: 1, completed: 0, failed: 1, skipped: 0.\\nstatus failed"); sys.exit(0)
        done = skipped = 0
        for nm in names:
            if nm in existing and conflict == "skip": skipped += 1
            else: open(state, "a").write(nm + "\\n"); done += 1
        print("Project import status: completed, total: %d, completed: %d, failed: 0, skipped: %d." % (len(names), done, skipped))
        print("status   completed\\n\\nStatus code =  0"); sys.exit(0)
    sys.exit(2)
''')


@pytest.fixture()
def fake(tmp_path, monkeypatch):
    exe = tmp_path / "cpdctl"
    exe.write_text(FAKE)
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    state = tmp_path / "state"
    state.write_text("")
    log = tmp_path / "log"
    monkeypatch.setenv("CPDCTL_PATH", str(exe))
    monkeypatch.setenv("FAKE_STATE", str(state))
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.delenv("FAKE_MODE", raising=False)
    return type("F", (), {"state": state, "log": log, "exe": exe})


def test_validation_messages():
    with pytest.raises(watsonx.WatsonxError, match="API key"):
        watsonx.validate_inputs("", PID, "ca-tor")
    with pytest.raises(watsonx.WatsonxError, match="UUID"):
        watsonx.validate_inputs(KEY, "no-es-uuid", "ca-tor")
    with pytest.raises(watsonx.WatsonxError, match="Región"):
        watsonx.validate_inputs(KEY, PID, "mars-1")


def test_regions_cover_documented_ones():
    assert {"us-south", "eu-de", "eu-gb", "jp-tok", "au-syd", "ca-tor"} == set(watsonx.REGIONS)


def test_connection_lists_existing(fake):
    fake.state.write_text("A\nB\n")
    assert watsonx.test_connection(KEY, PID, "ca-tor") == ["A", "B"]


def test_api_key_never_in_args_and_temp_dir_removed(fake, tmp_path):
    watsonx.test_connection(KEY, PID, "ca-tor")
    assert KEY not in fake.log.read_text()
    assert list(Path(tempfile.gettempdir()).glob("dd-gen-*")) == []


def test_region_passed_to_profile(fake):
    watsonx.test_connection(KEY, PID, "ca-tor")
    lines = fake.log.read_text()
    assert '"--region", "ca-tor"' in lines and "--cpd-config" in lines


def test_import_success(fake):
    from app.core import datadef
    from app.core.models import ColumnMeta
    dd = datadef.build_data_definition("X", [ColumnMeta("A", 4, "int")])
    res = watsonx.import_zip(KEY, PID, "ca-tor", datadef.build_zip([dd]), ["X"], "skip")
    assert res.ok and res.verified and "1 importado" in res.summary
    assert "X" in fake.state.read_text().split()
    assert KEY not in res.log


def test_import_skip_when_exists(fake):
    from app.core import datadef
    from app.core.models import ColumnMeta
    fake.state.write_text("X\n")
    dd = datadef.build_data_definition("X", [ColumnMeta("A", 4, "int")])
    res = watsonx.import_zip(KEY, PID, "ca-tor", datadef.build_zip([dd]), ["X"], "skip")
    assert "1 omitido" in res.summary and "rename" in res.summary


def test_import_failure_reported(fake, monkeypatch):
    from app.core import datadef
    from app.core.models import ColumnMeta
    monkeypatch.setenv("FAKE_MODE", "importfail")
    dd = datadef.build_data_definition("X", [ColumnMeta("A", 4, "int")])
    res = watsonx.import_zip(KEY, PID, "ca-tor", datadef.build_zip([dd]), ["X"], "skip")
    assert not res.ok and not res.verified


def test_forbidden_is_explained(fake, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "forbidden")
    with pytest.raises(watsonx.WatsonxError, match="Access control"):
        watsonx.test_connection(KEY, PID, "ca-tor")


def test_not_found_is_explained(fake, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "notfound")
    with pytest.raises(watsonx.WatsonxError, match="región"):
        watsonx.test_connection(KEY, PID, "ca-tor")


def test_missing_cpdctl(monkeypatch):
    monkeypatch.setenv("CPDCTL_PATH", "/no/existe")
    monkeypatch.setenv("PATH", "/nonexistent")
    monkeypatch.setattr(Path, "home", lambda: Path("/nonexistent-home"))
    monkeypatch.setattr(watsonx, "find_cpdctl", lambda: None)
    with pytest.raises(watsonx.WatsonxError, match="No se encontró cpdctl"):
        watsonx.test_connection(KEY, PID, "ca-tor")
