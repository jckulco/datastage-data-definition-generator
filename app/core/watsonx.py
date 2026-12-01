"""Importación de Data Definitions a watsonx (DataStage as a Service) con cpdctl.

Cada operación usa un archivo de configuración de cpdctl TEMPORAL (--cpd-config)
dentro de un directorio 0700 que se borra al terminar. Así la API key:
  - no se guarda en ~/.cpdctl/config,
  - no aparece en la lista de procesos (se pasa con --apikey-file),
  - no se persiste en la aplicación.

Autor: Julio César García Hernández · https://www.linkedin.com/in/jcgarciahdz/
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

# Verificadas con cpdctl 1.10.45: --region resuelve el host correcto.
REGIONS: dict[str, str] = {
    "us-south": "Dallas (us-south)",
    "eu-de": "Frankfurt (eu-de)",
    "eu-gb": "Londres (eu-gb)",
    "jp-tok": "Tokio (jp-tok)",
    "au-syd": "Sídney (au-syd)",
    "ca-tor": "Toronto (ca-tor)",
}
CONFLICT_MODES = ("skip", "rename", "replace")
_DEFAULT_URL = "https://api.dataplatform.cloud.ibm.com"
_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


class WatsonxError(Exception):
    """Error legible para mostrar al usuario."""


@dataclass
class ImportResult:
    ok: bool
    summary: str
    log: str
    verified: bool | None = None


def find_cpdctl() -> str | None:
    candidates = [os.environ.get("CPDCTL_PATH"), shutil.which("cpdctl"),
                  str(Path.home() / "bin" / "cpdctl"), "/usr/local/bin/cpdctl"]
    for c in candidates:
        if c and Path(c).is_file() and os.access(c, os.X_OK):
            return c
    return None


def validate_inputs(api_key: str, project_id: str, region: str) -> None:
    if not api_key or len(api_key.strip()) < 20:
        raise WatsonxError("Ingresa una API key de IBM Cloud válida.")
    if not _UUID.match(project_id.strip()):
        raise WatsonxError("El Project ID debe ser un UUID, p. ej. 11111111-2222-4333-8444-555555555555.")
    if region not in REGIONS:
        raise WatsonxError(f"Región no soportada: {region}.")


def _run(cpdctl: str, cfg: Path, args: list[str], timeout: int) -> subprocess.CompletedProcess:
    env = {**os.environ, "CPDCTL_ENABLE_DSJOB": "true"}
    env.pop("CPDCTL_TRACE", None)  # el trace imprimiría cabeceras de la petición
    try:
        return subprocess.run([cpdctl, "--cpd-config", str(cfg), *args], capture_output=True,
                              text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired as exc:
        raise WatsonxError(f"cpdctl tardó más de {timeout}s sin responder.") from exc


def _scrub(text: str, secret: str) -> str:
    return text.replace(secret, "***") if secret else text


def _explain(output: str) -> str:
    low = output.lower()
    if "forbidden" in low:
        return ("Acceso denegado. El usuario dueño de la API key no es miembro del proyecto: "
                "agrégalo (o a su Access Group) en Manage > Access control.")
    if "not found" in low:
        return ("Proyecto no encontrado. Revisa el Project ID y que la región sea la del proyecto "
                "(el host del navegador, p. ej. ca-tor.dai.cloud.ibm.com).")
    if "unauthorized" in low or "status code 400" in low or "401" in low:
        return "API key rechazada por IAM. Verifica que sea válida y no esté revocada."
    return output.strip().splitlines()[-1] if output.strip() else "Error desconocido de cpdctl."


class _Workspace:
    """Directorio temporal con la config de cpdctl y la API key."""

    def __init__(self, cpdctl: str, api_key: str, region: str):
        self.cpdctl, self.api_key, self.region = cpdctl, api_key.strip(), region
        self.dir: Path | None = None
        self.cfg: Path | None = None

    def __enter__(self) -> "_Workspace":
        self.dir = Path(tempfile.mkdtemp(prefix="dd-gen-"))
        os.chmod(self.dir, 0o700)
        self.cfg = self.dir / "config"
        key_file = self.dir / "key"
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(self.api_key)
        for args in (
            ["config", "user", "set", "u", "--apikey-file", str(key_file)],
            ["config", "profile", "set", "p", "--url", _DEFAULT_URL, "--region", self.region, "--user", "u"],
            ["config", "profile", "use", "p"],
        ):
            proc = _run(self.cpdctl, self.cfg, args, 30)
            if proc.returncode != 0:
                raise WatsonxError(_scrub(f"No se pudo configurar cpdctl: {proc.stderr or proc.stdout}", self.api_key))
        key_file.unlink()  # cpdctl ya guardó la credencial cifrada en el config temporal
        return self

    def run(self, args: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
        assert self.cfg
        return _run(self.cpdctl, self.cfg, args, timeout)

    def __exit__(self, *exc) -> None:
        if self.dir:
            shutil.rmtree(self.dir, ignore_errors=True)


def _require_cpdctl() -> str:
    path = find_cpdctl()
    if not path:
        raise WatsonxError("No se encontró cpdctl. Instálalo desde github.com/IBM/cpdctl/releases "
                           "o define la variable CPDCTL_PATH.")
    return path


def _list_tabledefs(ws: _Workspace, project_id: str) -> list[str]:
    proc = ws.run(["dsjob", "list-tabledefs", "--project-id", project_id], 60)
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0 or "Error running dsjob" in out:
        raise WatsonxError(_explain(_scrub(out, ws.api_key)))
    names = []
    for line in out.splitlines():
        line = line.strip()
        if not line or line == "..." or line.startswith(("Total:", "Status code", "cpdctl version", "Warning")):
            continue
        names.append(line)
    return names


def test_connection(api_key: str, project_id: str, region: str) -> list[str]:
    """Verifica credenciales y acceso; devuelve los Data Definitions existentes."""
    validate_inputs(api_key, project_id, region)
    cpdctl = _require_cpdctl()
    with _Workspace(cpdctl, api_key, region) as ws:
        return _list_tabledefs(ws, project_id.strip())


def import_zip(api_key: str, project_id: str, region: str, zip_bytes: bytes,
               names: list[str], conflict: str = "skip") -> ImportResult:
    validate_inputs(api_key, project_id, region)
    if conflict not in CONFLICT_MODES:
        raise WatsonxError(f"Modo de conflicto inválido: {conflict}")
    cpdctl = _require_cpdctl()
    project_id = project_id.strip()
    with _Workspace(cpdctl, api_key, region) as ws:
        assert ws.dir
        _list_tabledefs(ws, project_id)  # falla pronto si las credenciales o el acceso no sirven
        zip_path = ws.dir / "import.zip"
        zip_path.write_bytes(zip_bytes)
        proc = ws.run(["dsjob", "import-zip", "--project-id", project_id, "--file-name", str(zip_path),
                       "--conflict-resolution", conflict, "--no-compile", "--wait", "120"], 180)
        out = _scrub((proc.stdout or "") + (proc.stderr or ""), ws.api_key)
        if proc.returncode != 0 or "Error running dsjob" in out:
            return ImportResult(False, _explain(out), out)

        m = re.search(r"total:\s*(\d+),\s*completed:\s*(\d+),\s*failed:\s*(\d+),\s*skipped:\s*(\d+)", out)
        after = set(_list_tabledefs(ws, project_id))
        present = [n for n in names if n in after]
        if m:
            total, completed, failed, skipped = map(int, m.groups())
            ok = failed == 0 and completed + skipped >= 1 and len(present) == len(names)
            summary = f"Importación terminada: {completed} importado(s), {skipped} omitido(s), {failed} con error."
            if skipped and conflict == "skip":
                summary += " Ya existían con ese nombre; usa 'rename' o 'replace' si quieres cambiarlos."
        else:
            ok = len(present) == len(names)
            summary = "Importación terminada (sin resumen de cpdctl)."
        if not ok and not present:
            summary += " No aparecen en el proyecto tras la importación."
        return ImportResult(ok, summary, out, verified=bool(names) and len(present) == len(names))
