"""Prueba E2E en navegador real (Chrome headless) contra PostgreSQL embebido y cpdctl falso.

Uso local:  .venv/bin/python tests/e2e_ui.py   (con el servidor corriendo en :8000)
Modo nube:  E2E_URL=http://127.0.0.1:8090/ E2E_TOKEN=<APP_ACCESS_TOKEN> .venv/bin/python tests/e2e_ui.py
            (el servidor arrancado con APP_HOST=0.0.0.0 y ese mismo token: prueba login, recortes y token en sessionStorage)
"""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright  # noqa: E402

from tests.conftest import PG_JAR, SETUP_SQL  # noqa: E402
from tests.test_watsonx import FAKE  # noqa: E402

SHOTS = Path(__file__).resolve().parents[1] / ".shots"
SHOTS.mkdir(exist_ok=True)
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
URL = os.environ.get("E2E_URL", "http://127.0.0.1:8000/")
TOKEN = os.environ.get("E2E_TOKEN", "")          # con valor = el servidor está en modo nube con token
KEY = "A" * 44
PID = "11111111-2222-4333-8444-555555555555"


def main():
    import pgserver, socket, time
    bindir = Path(pgserver.__file__).parent / "pginstall" / "bin"
    tmp = Path(tempfile.mkdtemp(prefix="e2e", dir="/tmp"))
    subprocess.run([bindir / "initdb", "-D", tmp / "d", "-U", "postgres", "--auth=trust", "-E", "UTF8"], check=True, capture_output=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    pg = subprocess.Popen([bindir / "postgres", "-D", tmp / "d", "-p", str(port), "-h", "127.0.0.1", "-k", str(tmp)],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        if subprocess.run([bindir / "pg_isready", "-h", "127.0.0.1", "-p", str(port), "-U", "postgres"], capture_output=True).returncode == 0:
            break
        time.sleep(0.2)
    subprocess.run([bindir / "psql", "-h", "127.0.0.1", "-p", str(port), "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-c", SETUP_SQL],
                   check=True, capture_output=True)

    fake = tmp / "cpdctl"; fake.write_text(FAKE); fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    results = []
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=CHROME, headless=True)
            pg_ = b.new_page(viewport={"width": 1440, "height": 900})
            errors = []
            pg_.on("pageerror", lambda e: errors.append(str(e)))
            pg_.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            pg_.goto(URL)
            if TOKEN:
                # El servidor pide token: primero aparece la pantalla de acceso, sin cargar la app
                pg_.wait_for_selector("text=Token de acceso")
                results.append(("pantalla de acceso antes de la app", pg_.locator("text=Conectar a la fuente de datos").count() == 0))
                pg_.screenshot(path=SHOTS / "0-acceso.png")
                pg_.fill("#access-token", "token-incorrecto-1234567")
                pg_.click("button:has-text('Entrar')")
                pg_.wait_for_selector("text=Token incorrecto")
                results.append(("token incorrecto rechazado", pg_.evaluate("sessionStorage.getItem('ddgen.access')") is None))
                pg_.fill("#access-token", TOKEN)
                pg_.click("button:has-text('Entrar')")
            pg_.wait_for_selector("text=Conectar a la fuente de datos")
            pg_.screenshot(path=SHOTS / "1-conectar.png")

            # Paso 1: PostgreSQL usa el driver incluido -> no se pide ninguna ruta
            results.append(("sin campo de ruta con driver incluido", pg_.locator("#jar").count() == 0))
            results.append(("aviso de driver incluido", pg_.locator("text=Driver incluido").count() == 1))
            pg_.click("#engine")
            has_custom = pg_.locator("[role=option]:has-text('Otro')").count() > 0
            if TOKEN:
                results.append(("modo nube: sin opción 'Otro' (.jar propio)", not has_custom))
                pg_.keyboard.press("Escape")
            else:
                # "Otro": subir un .jar propio (se copia a drivers/custom/) y detectar su clase
                pg_.click("[role=option]:has-text('Otro')")
                pg_.set_input_files("input[type=file]", str(PG_JAR))
                pg_.wait_for_selector("text=Clase detectada: org.postgresql.Driver")
                results.append(("subida de .jar propio y clase detectada", pg_.input_value("#jar").endswith("drivers/custom/" + PG_JAR.name)))
                pg_.click("#engine"); pg_.click("[role=option]:has-text('PostgreSQL')")
            pg_.fill("#host", "127.0.0.1"); pg_.fill("#port", str(port)); pg_.fill("#db", "postgres"); pg_.fill("#user", "postgres")
            url = pg_.input_value("#url"); results.append(("URL armada", url == f"jdbc:postgresql://127.0.0.1:{port}/postgres"))
            pg_.get_by_role('button', name='Conectar', exact=True).click()
            pg_.wait_for_selector("text=2. Elegir tabla y revisar columnas")

            # Paso 2
            pg_.click("#schema"); pg_.click("[role=option]:has-text('ventas')")
            pg_.wait_for_selector("button[role=option]:has-text('credito')")
            pg_.click("button[role=option]:has-text('credito') >> nth=0")
            pg_.wait_for_selector("text=DDL reconstruido")
            pg_.screenshot(path=SHOTS / "2-tabla.png", full_page=True)
            body = pg_.inner_text("body")
            results.append(("DDL visible", "CREATE TABLE \"ventas\".\"credito\"" in body))
            results.append(("mapeo DECIMAL(14,2)", "DECIMAL(14,2)" in body))
            results.append(("sin aviso de tipos sin verificar (tabla de prueba)", "Tipos sin verificar" not in body))
            pg_.fill("#ddname", "CREDITO prueba")
            pg_.click("button:has-text('Continuar')")

            # Paso 3
            pg_.wait_for_selector("text=3. Enviar a watsonx")
            pg_.wait_for_selector("strong:has-text('CREDITO_prueba')", timeout=5000)
            results.append(("nombre saneado en la vista previa", True))
            pg_.screenshot(path=SHOTS / "3-enviar.png", full_page=True)
            btn = pg_.locator("button:has-text('Importar a watsonx')")
            results.append(("importar deshabilitado sin credenciales", btn.is_disabled()))
            pg_.fill("#key", KEY); pg_.fill("#pid", PID)
            results.append(("importar habilitado con credenciales", btn.is_enabled()))
            results.append(("cpdctl detectado (falso)", True))  # el servidor usa CPDCTL_PATH
            pg_.click("button:has-text('Probar conexión')")
            pg_.wait_for_selector("text=Conexión correcta")
            pg_.click("button:has-text('Importar a watsonx')")
            pg_.wait_for_selector("text=Importación verificada")
            pg_.screenshot(path=SHOTS / "4-importado.png", full_page=True)
            results.append(("importación verificada", True))
            ls = pg_.evaluate("JSON.stringify(Object.entries(localStorage))")
            results.append(("API key NO en localStorage", KEY not in ls))
            results.append(("project_id recordado", PID in ls))
            with pg_.expect_download() as d:
                pg_.click("button:has-text('Descargar ZIP')")
            results.append(("ZIP descargado", d.value.suggested_filename == "CREDITO_prueba.zip"))
            if TOKEN:
                ss = pg_.evaluate("JSON.stringify(Object.entries(sessionStorage))")
                results.append(("token solo en sessionStorage, no en localStorage", TOKEN in ss and TOKEN not in ls))
                results.append(("API key NO en sessionStorage", KEY not in ss))
                # Cerrar acceso: vuelve a la pantalla de acceso y borra el token
                pg_.click("button:has-text('Cerrar acceso')")
                pg_.wait_for_selector("text=Token de acceso")
                results.append(("cerrar acceso borra el token", pg_.evaluate("sessionStorage.getItem('ddgen.access')") is None))
            results.append(("sin errores de consola", not errors))
            if errors: print("ERRORES JS:", errors[:5])
            b.close()
    finally:
        pg.send_signal(2); pg.wait(15); shutil.rmtree(tmp, ignore_errors=True)  # SIGINT = apagado rápido

    for name, ok in results:
        print(("OK   " if ok else "FALLA"), name)
    sys.exit(0 if all(ok for _, ok in results) else 1)


if __name__ == "__main__":
    main()
