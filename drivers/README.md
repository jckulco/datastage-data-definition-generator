# Drivers JDBC

Parte de [DataStage Data Definition Generator](../README.md) · Autor: Julio César García Hernández ([LinkedIn](https://www.linkedin.com/in/jcgarciahdz/)).

Esta carpeta se llena sola: los drivers incluidos se descargan de **Maven Central** la primera vez que te conectas
(o con `python -m app.core.drivers`). Cada descarga se verifica contra un SHA-256 fijado en `app/core/drivers.py`;
si no coincide, se descarta. Los `.jar` **no se versionan en git** (ver `.gitignore`).

| Motor | Artefacto Maven | Versión | Licencia |
|---|---|---|---|
| PostgreSQL | `org.postgresql:postgresql` | 42.7.13 | BSD-2-Clause |
| Microsoft SQL Server | `com.microsoft.sqlserver:mssql-jdbc` | 13.4.0.jre11 | MIT |

`custom/` guarda los `.jar` que subes desde la interfaz con el motor "Otro". Un `.jar` se ejecuta dentro de la JVM
de la aplicación: sube únicamente drivers de fuentes confiables.

## Añadir un motor

1. Agrega una entrada `Driver(...)` en `DRIVERS` de `app/core/drivers.py` (grupo, artefacto, versión, SHA-256 y clase).
   El SHA-256 se obtiene de `shasum -a 256 archivo.jar` y debe coincidir con el publicado en Maven Central.
2. Agrega el preset en `PRESETS` de `app/web/server.py` (`id` igual al de `DRIVERS`, plantilla de URL y puerto, `"bundled": True`).
3. Revisa la licencia del driver antes de publicarlo o redistribuirlo: algunos (Oracle, Db2, etc.) tienen condiciones propias.
