# DataStage Data Definition Generator

> Genera **Data Definitions** de DataStage a partir de las tablas de tu base de datos y los importa directamente a **IBM watsonx / Cloud Pak for Data as a Service**.

**Autor:** Julio César García Hernández · [LinkedIn](https://www.linkedin.com/in/jcgarciahdz/)

Aplicación local (Python + interfaz [Carbon](https://carbondesignsystem.com/)) que:

1. se conecta a una base de datos con un **driver JDBC incluido** (PostgreSQL y SQL Server) o con **tu propio `.jar`** para otros motores,
2. te deja elegir tablas y ver columnas, tipos y DDL,
3. genera un **Data Definition** de DataStage y lo **importa a watsonx / Cloud Pak for Data as a Service**.

Sirve para no armar Data Definitions a mano en DataStage Anywhere (que no importa metadatos y usa Runtime Column Propagation); un stage Transformer sí necesita un Data Definition.

Bases probadas: **PostgreSQL** (servidor real en las pruebas automáticas) y **Microsoft SQL Server** (importación real de una tabla a un proyecto de watsonx, verificada manualmente).

## Cómo funciona

```mermaid
flowchart LR
    UI["Interfaz Carbon<br/>(React, 3 pasos)"] -->|"/api/*"| API["FastAPI<br/>app/web/server.py"]
    API --> JDBC["jdbc.py<br/>JPype + driver .jar"]
    API --> DD["datadef.py + type_mapping.py<br/>JSON y ZIP del Data Definition"]
    API --> WX["watsonx.py<br/>cpdctl con config temporal"]
    JDBC --> DB[("PostgreSQL / SQL Server / otro")]
    WX --> CPD["watsonx<br/>DataStage as a Service"]
    API --> DRV["drivers.py<br/>Maven Central + SHA-256"]
```

| Módulo | Qué hace |
|---|---|
| `app/core/jdbc.py` | Conecta por JDBC (JPype + `URLClassLoader`), lee esquemas, tablas, columnas, PK y comentarios; reconstruye el DDL. |
| `app/core/type_mapping.py` | Traduce tipos JDBC a tipos DataStage y marca cuáles están verificados contra la plataforma. |
| `app/core/datadef.py` | Genera el JSON del Data Definition (idéntico al export real) y el ZIP importable. |
| `app/core/watsonx.py` | Importa con `cpdctl` usando una config temporal, valida entradas, explica errores y verifica el resultado. |
| `app/core/drivers.py` | Registro de drivers incluidos: descarga desde Maven Central con SHA-256 fijado y subida de `.jar` propios. |
| `app/web/server.py` | API HTTP (FastAPI) y servidor de la interfaz compilada. |
| `frontend/` | Interfaz Carbon de 3 pasos: Conectar, Elegir tabla, Enviar a watsonx. |

## Requisitos

- Python 3.10+
- Java 11+ (JVM para JPype)
- Node.js 18+ (solo para compilar la interfaz)
- [`cpdctl`](https://github.com/IBM/cpdctl/releases) con el plugin dsjob (versión probada: 1.10.45). Debe estar en el `PATH`, en `~/bin/cpdctl`, o indicarse con la variable `CPDCTL_PATH`.
- Internet la primera vez que te conectas a un motor con driver incluido (se descarga de Maven Central).
- Una API key de IBM Cloud, el Project ID y la región del proyecto.

## Instalación y arranque

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cd frontend && npm install && npm run build && cd ..
.venv/bin/python run.py          # abre http://127.0.0.1:8000
```

Por defecto la app escucha solo en `127.0.0.1`, sin autenticación (uso **local**). Para ejecutarla en un servidor, ver [Despliegue en la nube](#despliegue-en-la-nube): ahí exige un token de acceso.

## Uso

1. **Conectar**: elige el motor, indica servidor/puerto/BD (la URL JDBC se arma sola), usuario y contraseña. Con **"Otro (cargar driver .jar)"** subes tu `.jar` (o escribes su ruta) y escribes la URL JDBC.
2. **Elegir tabla**: esquema, tablas/vistas, columnas a incluir y nombre del Data Definition.
3. **Enviar a watsonx**: API key, Project ID, región y qué hacer si ya existe (omitir / renombrar / reemplazar). También puedes descargar el ZIP para importarlo a mano.

## Variables de entorno

| Variable | Para qué sirve |
|---|---|
| `CPDCTL_PATH` | Ruta a `cpdctl` si no está en el `PATH` ni en `~/bin/`. |
| `PG_JDBC_JAR` | Solo pruebas: usa este `.jar` de PostgreSQL en lugar del incluido. |
| `APP_HOST` | Interfaz donde escucha. Por defecto `127.0.0.1`. Cualquier otro valor (p. ej. `0.0.0.0`) activa el **modo nube** y exige `APP_ACCESS_TOKEN`. |
| `PORT` | Puerto. Por defecto `8000` (Code Engine inyecta `8080`). |
| `APP_ACCESS_TOKEN` | Token de acceso (mínimo 16 caracteres). Obligatorio si `APP_HOST` no es loopback; la app **no arranca** sin él. |
| `ALLOW_CUSTOM_JARS` | `true`/`false`. Permite subir `.jar` propios. Por defecto `true` en local y `false` en modo nube. |
| `SESSION_TTL_MIN` | Minutos de inactividad tras los cuales se cierra una sesión JDBC. Por defecto `30`. |

## Referencia de la API

Documentación interactiva en `http://127.0.0.1:8000/api/docs` (OpenAPI).

En modo nube, todas las rutas `/api/*` (incluida la documentación) exigen `Authorization: Bearer <APP_ACCESS_TOKEN>`, salvo `GET /api/access`. La interfaz estática es pública.

| Método y ruta | Descripción |
|---|---|
| `GET /api/access` | Pública. Indica si el servidor exige token (`auth_required`) y si el enviado es válido (`authorized`). |
| `GET /api/config` | Motores, regiones, modos de conflicto, si `cpdctl` está disponible y si se permiten `.jar` propios. |
| `POST /api/driver/inspect` | Detecta la clase del driver en un `.jar` local. |
| `POST /api/driver/upload?filename=` | Sube un `.jar` (cuerpo binario) a `drivers/custom/`. |
| `POST /api/connect` | Abre una sesión JDBC (`engine` para drivers incluidos o `jar_paths` para uno propio). |
| `POST /api/disconnect` | Cierra la sesión. |
| `GET /api/tables`, `GET /api/columns` | Tablas de un esquema; columnas, mapeo de tipos y DDL de una tabla. |
| `POST /api/preview`, `POST /api/download` | JSON del Data Definition; ZIP importable. |
| `POST /api/watsonx/test`, `POST /api/watsonx/import` | Prueba de credenciales; importación con verificación. |

## Drivers JDBC

PostgreSQL (`postgresql-42.7.13`) y SQL Server (`mssql-jdbc-13.4.0.jre11`) no se versionan en git: se descargan de Maven Central a `drivers/` al conectarte por primera vez, o con `python -m app.core.drivers`. Cada descarga se verifica contra un SHA-256 fijado en `app/core/drivers.py`. Los `.jar` que subes con "Otro" se guardan en `drivers/custom/`; un `.jar` se ejecuta dentro de la JVM de la app, así que usa solo drivers de fuentes confiables. Para añadir un motor, ver [`drivers/README.md`](drivers/README.md).

## Notas sobre watsonx

- **La región es obligatoria.** El perfil de `cpdctl` se crea con `--region`; sin ella `cpdctl` va a Dallas y responde 404. Regiones: `us-south`, `eu-de`, `eu-gb`, `jp-tok`, `au-syd`, `ca-tor`.
- **Permisos:** la identidad de la API key debe pertenecer al *Access Group* del proyecto; si no, el error es `Forbidden`.
- `list-projects` devuelve vacío aunque haya acceso; la app usa siempre `--project-id`.
- Tras importar, la app vuelve a listar los Data Definitions para **verificar** que el nuevo existe.

## Tipos de datos

Verificados contra la plataforma (importados y comprobados en DataStage): `BIGINT`, `INTEGER`, `VARCHAR`, `DATE`, `DECIMAL`, `CHAR`, `TIMESTAMP`, `TIME`, `BIT`, `LONGVARCHAR`, `SMALLINT`, `TINYINT`, `FLOAT`, `DOUBLE`, `BINARY`.

**Sin verificar** (la interfaz los marca "sin verificar"): `REAL`, `NCHAR`, `NVARCHAR`, `VARBINARY`, `LONGVARBINARY`, `LONGNVARCHAR`. Se generan siguiendo el mismo formato, pero revisa el resultado en DataStage antes de usarlo en producción. Un `NUMERIC` sin precisión (PostgreSQL) genera una advertencia.

## Seguridad de la API key

- Se envía solo al servidor local y se pasa a `cpdctl` con `--apikey-file`, en un directorio temporal con permisos 0600 que se borra al terminar.
- **Nunca** se guarda en disco ni en `localStorage`. El navegador solo recuerda `project_id` y región.
- Si pegaste una API key en un chat, ticket o correo, **revócala** y crea otra.

## Despliegue en la nube

La misma app corre en local (sin token) o en un servidor (con token). El modo se decide solo por variables de entorno: si `APP_HOST` no es loopback, la app **exige** `APP_ACCESS_TOKEN` y se niega a arrancar sin él.

En modo nube:

- Todas las rutas `/api/*` piden `Authorization: Bearer <token>`; la interfaz muestra una pantalla de acceso. El token se guarda solo en `sessionStorage` (se pierde al cerrar la pestaña). La API key de IBM Cloud nunca se guarda.
- No se permite subir `.jar` propios (`ALLOW_CUSTOM_JARS=false`); solo los drivers incluidos (PostgreSQL y SQL Server).
- Las sesiones JDBC inactivas se cierran solas (`SESSION_TTL_MIN`) y todas se cierran al apagar.

### IBM Code Engine (desde GitHub, con el `Dockerfile`)

El [`Dockerfile`](Dockerfile) compila la interfaz, instala Java, `cpdctl` (con SHA-256 fijado) y descarga los drivers; corre como usuario no root y escucha en `$PORT` (8080).

```bash
# 1. Secreto con el token (genera uno largo y aleatorio)
ibmcloud ce secret create --name ddgen-secret --from-literal APP_ACCESS_TOKEN="$(openssl rand -hex 24)"

# 2. Aplicación: construida desde el repo con el Dockerfile
ibmcloud ce application create --name ddgen \
  --build-source https://github.com/<usuario>/<repo> --build-strategy dockerfile \
  --port 8080 --env-from-secret ddgen-secret \
  --min-scale 1 --max-scale 1
```

Puntos importantes:

- **`--min-scale 1 --max-scale 1` es obligatorio.** Las sesiones JDBC viven en la memoria de un solo proceso; con varias instancias, o escalando a cero, la sesión se perdería entre peticiones.
- Con un repositorio público no hace falta nada más; si es privado, Code Engine necesita credenciales de Git para clonarlo (ver su documentación).
- El endpoint es **público** por defecto. El token es un secreto compartido: no da identidad individual ni auditoría por usuario. Para algo más estricto, usa un endpoint privado (`--visibility=private`, requiere VPC) o un proxy con autenticación.
- **El servidor debe alcanzar la base de datos.** Una instancia en Code Engine no ve una base on-premise o en tu red local sin conectividad privada.
- El sistema de archivos es efímero (los drivers ya van dentro de la imagen).
- `cpdctl` solo existe para linux/amd64, ppc64le y s390x; la imagen es **linux/amd64** y el build aborta en otra arquitectura. Si construyes localmente en un Mac con Apple Silicon, usa `--platform linux/amd64`.
- **El `Dockerfile` no se ha probado todavía**: se escribió sin acceso a Docker. La primera prueba real es el build en Code Engine; si falla, el log del build indica el paso.

Para probar el modo nube sin contenedor:

```bash
APP_HOST=0.0.0.0 PORT=8090 APP_ACCESS_TOKEN=un-token-largo-123456 .venv/bin/python run.py
```

## Pruebas

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q                      # 118 pruebas; usan PostgreSQL real (pgserver) y un cpdctl falso
.venv/bin/python run.py &                          # para la prueba E2E (Chrome + Playwright)
.venv/bin/python tests/e2e_ui.py
```

La E2E usa Google Chrome en la ruta de macOS (editar `CHROME` en `tests/e2e_ui.py` si es otra) y un `cpdctl` falso, así que **no toca watsonx**. Debe correrse con el servidor iniciado con `CPDCTL_PATH`, `FAKE_STATE` y `FAKE_LOG` apuntando al falso (ver `tests/test_watsonx.py::FAKE`).

Para la E2E en modo nube, arranca el servidor con `APP_HOST=0.0.0.0` y `APP_ACCESS_TOKEN=<token>`, y ejecuta `E2E_URL=http://127.0.0.1:<puerto>/ E2E_TOKEN=<token> .venv/bin/python tests/e2e_ui.py`.

## Limitaciones conocidas

- **SQL Server**: se probó a mano contra un servidor real (una tabla importada con éxito a un proyecto de watsonx). No hay pruebas automáticas para SQL Server; solo detección de la clase del driver y el mensaje de conexión rechazada.
- **Importación real a watsonx**: verificada a mano con una tabla de SQL Server. Las pruebas automáticas usan un `cpdctl` falso y no tocan la plataforma. El JSON generado es idéntico a un export real.
- Los tipos listados como "sin verificar".
- **Imagen Docker / Code Engine**: el `Dockerfile` no se ha construido ni ejecutado aún (ver [Despliegue en la nube](#despliegue-en-la-nube)). El modo nube sí se probó ejecutando la app directamente (pruebas y E2E).

## Licencia y autoría

Distribuido bajo licencia [MIT](LICENSE). Copyright © 2026 Julio César García Hernández.

Creado y mantenido por **Julio César García Hernández** · [linkedin.com/in/jcgarciahdz](https://www.linkedin.com/in/jcgarciahdz/).

Este es un proyecto personal y **no es un producto oficial de IBM**. IBM, watsonx, DataStage y Cloud Pak for Data son marcas de International Business Machines Corporation. Los drivers JDBC se descargan de sus fuentes originales y conservan sus propias licencias (ver [`drivers/README.md`](drivers/README.md)).
