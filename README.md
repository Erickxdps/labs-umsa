<p align="center">
  <img src="app/static/img/umsa-escudo.png" alt="Escudo UMSA" height="120">&nbsp;&nbsp;&nbsp;&nbsp;
  <img src="app/static/img/fcpn-escudo.png" alt="Escudo FCPN" height="90">
</p>

<h1 align="center">Control de Uso de Laboratorios</h1>

<p align="center">
  <strong>Carrera de Informática · Facultad de Ciencias Puras y Naturales · Universidad Mayor de San Andrés (La Paz, Bolivia)</strong>
</p>

Aplicación web para registrar, controlar y auditar el uso de los laboratorios de computación de la Carrera de Informática de la UMSA. Centraliza el horario regular por gestión, la bitácora de ingresos y salidas, las reservas eventuales, el seguimiento de incidencias y los reportes exportables a Excel. Está construida con **Flask** y **PostgreSQL** mediante SQL explícito con `psycopg 3` (sin ORM), delegando al motor de base de datos la prevención de choques y la auditoría automática.

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white" alt="Flask 3.1">
  <img src="https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL 16">
  <img src="https://img.shields.io/badge/psycopg-3-336791" alt="psycopg 3">
  <img src="https://img.shields.io/badge/pruebas-71-2EA44F" alt="Pruebas 71">
  <img src="https://img.shields.io/badge/despliegue-Azure%20for%20Students-0078D4?logo=microsoftazure&logoColor=white" alt="Despliegue Azure for Students">
  <img src="https://img.shields.io/badge/imágenes-CC%20BY--SA%204.0-lightgrey" alt="Licencia de imágenes CC BY-SA 4.0">
</p>

## Contenido

- [Capturas](#capturas)
- [Qué hace](#qué-hace)
- [Roles y permisos](#roles-y-permisos)
- [Por qué PostgreSQL hace el trabajo pesado](#por-qué-postgresql-hace-el-trabajo-pesado)
- [Datos reales](#datos-reales)
- [Instalación local](#instalación-local)
- [Usuarios de desarrollo local](#usuarios-de-desarrollo-local)
- [Pruebas](#pruebas)
- [Despliegue en la nube](#despliegue-en-la-nube)
- [Documentación](#documentación)
- [Estructura del proyecto](#estructura-del-proyecto)
- [Créditos de imágenes](#créditos-de-imágenes)
- [Autor](#autor)

## Capturas

| | |
| :---: | :---: |
| ![Inicio de sesión](docs/capturas/login.png)<br><sub>Inicio de sesión con identidad institucional UMSA</sub> | ![Panel principal](docs/capturas/panel.png)<br><sub>Tablero en vivo: ocupación actual, agenda del día e indicadores</sub> |
| ![Horario semanal](docs/capturas/horario.png)<br><sub>Grilla de horario regular semanal (lunes a sábado) imprimible</sub> | ![Catálogo de laboratorios](docs/capturas/laboratorios.png)<br><sub>Estado operativo, capacidad e incidencias abiertas por laboratorio</sub> |

## Qué hace

| Módulo | Funciones |
| --- | --- |
| Panel principal | Tablero en vivo para gestores (ocupación actual, agenda del día, reservas aprobadas y alerta de sesiones abiertas de días anteriores) y panel «Mi clase» para docentes con ingreso rápido en un clic |
| Bitácora de uso | Registro de ingreso y salida (rápido o manual), vinculación automática a horario regular o reserva aprobada, registro multi-laboratorio en una sola transacción y consulta histórica filtrable |
| Horarios regulares | Asignación semanal por gestión académica (lunes a sábado, 06:45–22:00) en grilla visual imprimible con acomodación automática de clases simultáneas |
| Reservas eventuales | Solicitud de laboratorios para exámenes, reposiciones o talleres, con flujo de aprobación, rechazo con respuesta y cancelación |
| Incidencias | Reporte de fallas de hardware, software, red, sistema eléctrico, mobiliario u otros, vinculables a un uso, con seguimiento de estado (`abierta`, `en_proceso`, `resuelta`) |
| Catálogos | Gestión de laboratorios, docentes (con título académico `Lic.`, `Ing.`, `M.Sc.`, `Ph.D.`), materias, gestiones académicas y cuentas de usuario |
| Reportes y Excel | Horas y sesiones por docente, ocupación por laboratorio, materias, distribución por día y cumplimiento del horario regular; vista imprimible y exportación a `.xlsx` (4 hojas) |
| Auditoría | Bitácora automática en PostgreSQL de altas, modificaciones con antes/después y bajas en todas las tablas operativas |

## Roles y permisos

Todos los usuarios autenticados pueden consultar el listado de laboratorios (`/laboratorios`), reportar incidencias (`/incidencias/nueva`) y cambiar su propia contraseña en **Cambiar contraseña** (`/mi-cuenta`).

| Rol | Facultades |
| --- | --- |
| **Administrador (`admin`)** | Control total: todo lo del encargado más administración de gestiones académicas (y definición de la única gestión activa), gestión de usuarios y roles, eliminación de registros y catálogos sin dependencias históricas, y visor de auditoría |
| **Encargado (`encargado`)** | Operación diaria: tablero en vivo, bitácora completa (para cualquier docente y fecha pasada o actual), horarios regulares, aprobación/rechazo/registro directo de reservas, resolución de incidencias, alta y edición de laboratorios, docentes y materias, reportes y descarga en Excel |
| **Docente (`docente`)** | Operación sobre sus propias clases: panel personal con ingreso rápido (desde 20 minutos antes hasta el fin de la clase), marcado de salida con asistencia y observaciones, registro manual acotado a los últimos 2 días, consulta de su horario e historial, y solicitud o cancelación de sus reservas |

## Por qué PostgreSQL hace el trabajo pesado

Las reglas críticas de integridad viven en PostgreSQL (`db/01_schema.sql` y `db/02_logica.sql`) y no solo en Python, de modo que se cumplen incluso ante acceso concurrente o inserciones directas por SQL:

- **Prevención de solapamientos con `EXCLUDE USING gist` y `timerange`:** define el tipo de rango personalizado `timerange` semiabierto `[inicio, fin)` (apoyado en `btree_gist` y `citext`) para bloquear choques en horarios, reservas vigentes (`pendiente` / `aprobada`) y usos sin impedir clases contiguas (p. ej. `08:00–10:00` y `10:00–12:00`). Una sesión abierta (`hora_salida IS NULL`) genera `[hora_ingreso, ∞)` y bloquea el laboratorio el resto del día; en `gestion`, `daterange(..., '[]')` evita gestiones con fechas superpuestas y un índice único parcial garantiza una sola gestión activa.
- **Misma clase en varios laboratorios simultáneos (`WITH <>`):** en la carrera una misma clase puede dictarse a la vez en más de un ambiente (caso real: `INF-323` paralelo `A` en `LASIN 1` y `LASIN 2`). Las restricciones `ex_horario_docente` y `ex_uso_docente` emplean `(materia_id::text || '-' || paralelo) WITH <>` (con `coalesce` en `registro_uso`) para impedir que un docente figure en dos clases *distintas* a la misma hora, pero permitiendo la misma clase en varios laboratorios; el ingreso rápido los registra todos en una sola transacción.
- **Triggers de validación cruzada:** `tg_validar_uso` exige laboratorio `operativo`, docente `activo`, fecha no futura y respeto a la capacidad (cuando está definida); `tg_validar_reserva` y `tg_validar_horario_reserva` impiden cruces entre `reserva` y `horario` en ambos sentidos; `tg_incidencia_fecha` sella o limpia `fecha_resolucion` automáticamente.
- **Auditoría automática en `JSONB` sin `password_hash`:** `tg_auditar` cubre las 9 tablas operativas, identifica al usuario de aplicación mediante `set_config('app.usuario', ...)`, elimina siempre `password_hash` antes de guardar (`to_jsonb(...) - 'password_hash'`) y omite actualizaciones que solo tocan `ultimo_acceso` para no llenar la bitácora en cada inicio de sesión.
- **Cálculo analítico en el motor:** la función `fn_cumplimiento(p_desde, p_hasta)` cruza las sesiones esperadas del horario regular ya concluidas con `registro_uso` mediante `generate_series` y `LEFT JOIN LATERAL`, junto con las vistas `v_uso_detalle`, `v_horario_detalle` y `v_estado_laboratorios`.

```mermaid
flowchart LR
    U["Navegador web<br/>(Docente / Encargado / Admin)"]
    subgraph VM["VM Ubuntu 24.04 LTS · Azure B1s"]
        N["nginx<br/>Proxy inverso (:80) + /static/"]
        W["Waitress + Flask 3.1<br/>127.0.0.1:8000 · psycopg 3"]
        PG[("PostgreSQL 16<br/>EXCLUDE/GiST · timerange<br/>Triggers · Auditoría JSONB<br/>Vistas · fn_cumplimiento")]
    end

    U <-->|"HTTP :80"| N
    N <-->|"Proxy HTTP"| W
    W <-->|"SQL explícito (localhost:5432)"| PG
```

## Datos reales

La base principal no carga datos ficticios. Los datos provienen del **Sistema de Seguimiento Académico (SSA)** de la Carrera de Informática UMSA (`ssainformatica.umsa.bo > Inscripciones > Horarios`, Pensum 2023 AJUSTADO), conservados en [`db/datos_reales/ssa_horarios_2026.txt`](db/datos_reales/ssa_horarios_2026.txt) e importados con [`scripts/cargar_reales.py`](scripts/cargar_reales.py) (atajo `./cargar_datos_reales.sh`):

- **8 laboratorios:** `LASIN 1`, `LASIN 2`, `LASIN 3` (70 puestos cada uno) y `P3-Lab1`, `P3-Lab2`, `P3-Lab3`, `P3-Lab4`, `P4-Lab1` (50 puestos cada uno).
- **Catálogos y horarios:** **23 docentes**, **20 materias** y **18 bloques** de horario regular en laboratorio.
- **Gestiones académicas (Res. H.C.U. N.º 500/2025):** `I/2026` (`02/02/2026` al `20/06/2026`) y `II/2026` (`03/08/2026` al `18/12/2026`, marcada como activa).
- **Cuentas de docentes en producción:** al ejecutar `scripts/cargar_reales.py` sin `--clave-inicial`, cada docente recibe un usuario (`inicial del nombre + primer apellido`, p. ej. `mmorales`) y una **contraseña aleatoria distinta** guardada en `cuentas_docentes.csv` (permisos `600`, excluido del repositorio) para entregársela individualmente.

> **Nota sobre la cobertura del horario:** el listado consultado en el SSA corresponde únicamente a las materias habilitadas para la cuenta de un estudiante, por lo que el horario cargado todavía no abarca toda la oferta de la carrera. Asimismo, los campos no publicados por el SSA (`ci`, `categoria`, `semestre`, `nro_equipos`) quedan vacíos para completarse desde el sistema.

## Instalación local

Requisitos: **Python 3.12** (con `venv`) y **PostgreSQL 14 o superior** (PostgreSQL 16 recomendado) con las extensiones `btree_gist` y `citext`.

1. **Clonar el repositorio, crear el entorno virtual e instalar dependencias:**

   ```bash
   git clone https://github.com/Erickxdps/labs-umsa.git
   cd labs-umsa
   python3.12 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Configurar las variables de entorno:**

   Copie `.env.example` a `.env` y defina `DATABASE_URL` y `SECRET_KEY`:

   ```bash
   cp .env.example .env
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

3. **Crear el rol y las bases de datos en PostgreSQL:**

   Conéctese como superusuario (por ejemplo, `sudo -u postgres psql`) y ejecute:

   ```sql
   CREATE ROLE labs_app WITH LOGIN PASSWORD 'CAMBIAR';
   CREATE DATABASE labs_umsa OWNER labs_app;
   CREATE DATABASE labs_umsa_test OWNER labs_app;

   \c labs_umsa
   CREATE EXTENSION IF NOT EXISTS btree_gist;
   CREATE EXTENSION IF NOT EXISTS citext;

   \c labs_umsa_test
   CREATE EXTENSION IF NOT EXISTS btree_gist;
   CREATE EXTENSION IF NOT EXISTS citext;
   ```

   Ajuste el puerto (`5432` estándar o `5433` si usa el clúster local en `.pgdata`) y la contraseña en `.env`.

4. **Aplicar el esquema y crear el administrador:**

   ```bash
   python scripts/init_db.py --admin admin
   ```

   El asistente solicita una contraseña de al menos 8 caracteres. El script es idempotente; para borrar y recrear el esquema vacío desde cero use `python scripts/init_db.py --reset --admin admin` (pide escribir `SI`).

5. **Cargar los datos reales del SSA:**

   ```bash
   ./cargar_datos_reales.sh
   ```

   En desarrollo local puede fijar una clave común para las cuentas docentes con `./cargar_datos_reales.sh --clave-inicial labs2026`.

6. **Iniciar el servidor local:**

   ```bash
   ./iniciar.sh
   ```

   Inicia el clúster local en `.pgdata` (si existe), levanta Waitress y abre `http://127.0.0.1:5080` en su navegador (puede cambiar el puerto con `PUERTO=5081 ./iniciar.sh`).

## Usuarios de desarrollo local

| Cuenta | Rol | Cómo se crea en local |
| --- | --- | --- |
| `admin` | `admin` | A mano con `python scripts/init_db.py --admin admin` (p. ej. clave `labs2026`) |
| `encargado` | `encargado` | A mano desde el menú **Usuarios** entrando como `admin` (p. ej. clave `labs2026`) |
| Docentes (p. ej. `mmorales`) | `docente` | Con `./cargar_datos_reales.sh --clave-inicial labs2026` (**solo desarrollo local**; en producción omita `--clave-inicial` para generar contraseñas aleatorias en `cuentas_docentes.csv`) |

## Pruebas

La suite cuenta con **71 pruebas** automatizadas con `pytest`: pruebas directas contra PostgreSQL (`tests/test_base_datos.py`) y pruebas de integración HTTP, roles, CSRF y exportación Excel (`tests/test_app.py`). Usa datos ficticios propios definidos en `tests/datos_prueba.py` sobre la base aislada `labs_umsa_test` sin tocar `labs_umsa`:

```bash
source .venv/bin/activate
export TEST_DATABASE_URL="postgresql://labs_app:CAMBIAR@localhost:5432/labs_umsa_test"
pytest
```

## Despliegue en la nube

El sistema está desplegado en **https://labs-umsa.chilecentral.cloudapp.azure.com** (HTTPS con Let's Encrypt).

La carpeta `deploy/` automatiza el despliegue completo en una máquina virtual **Standard_B2ats_v2** (2 vCPU, 1 GB de RAM) de **Azure for Students** en la región `chilecentral` (Santiago de Chile), con Ubuntu 24.04 LTS y disco Premium SSD de 64 GB. El tamaño y el disco están incluidos en los servicios gratuitos de la suscripción de estudiante:

- [`deploy/azure_crear_vm.sh`](deploy/azure_crear_vm.sh): asigna un nombre gratuito `*.cloudapp.azure.com` (`dominio`), crea el grupo de recursos, la VM y abre el puerto 80 (`crear`), empaqueta y despliega el proyecto (`subir`), abre PostgreSQL solo para su IP (`abrir-postgres`) y gestiona la VM (`encender`, `apagar`, `estado`, `ssh`, `borrar`).
- [`deploy/gcp_crear_vm.sh`](deploy/gcp_crear_vm.sh): alternativa equivalente para una VM e2-micro de Google Cloud.
- [`deploy/instalar_vm.sh`](deploy/instalar_vm.sh): instalación idempotente dentro de la VM — zona horaria `America/La_Paz`, 1 GB de swap, PostgreSQL 16 ajustado a 1 GB de RAM (solo `localhost` por defecto), credenciales aleatorias en `/opt/labs-umsa/.env`, servicio `systemd` con Waitress en `127.0.0.1:8000`, `nginx` en el puerto 80, respaldo diario con `pg_dump -Fc` a las 03:00 (retención de 14 días) y cortafuegos `ufw`.
- **Control de costos:** Azure for Students no pide tarjeta; solo la IP pública estática descuenta unos centavos del crédito de 100 USD. Apague la VM cuando no se utilice (`./deploy/azure_crear_vm.sh apagar`, que la desasigna); la IP no cambia al volver a encenderla.

Consulte el paso a paso completo en la [Guía de despliegue](docs/DESPLIEGUE.md).

## Documentación

- [Guía de despliegue en Azure for Students](docs/DESPLIEGUE.md)
- [Documentación técnica](docs/DOCUMENTACION_TECNICA.md)
- [Banco de preguntas y consultas SQL](docs/BANCO_DE_PREGUNTAS.md)

## Estructura del proyecto

```text
labs-umsa/
├── app/
│   ├── __init__.py          # Fábrica create_app(), CSRF, filtros Jinja2 y errores HTTP
│   ├── db.py                # Conexión psycopg 3 por petición, America/La_Paz y SAVEPOINT
│   ├── auth.py              # Inicio/cierre de sesión, cambio de clave y decoradores de rol
│   ├── formularios.py       # Validación de formularios y redirecciones seguras
│   ├── panel.py             # Tablero en vivo (gestores) y panel "Mi clase" (docentes)
│   ├── usos.py              # Bitácora de uso, ingreso rápido multi-laboratorio y salida
│   ├── horarios.py          # Grilla semanal y administración de horario regular
│   ├── reservas.py          # Solicitud, aprobación, rechazo y cancelación de reservas
│   ├── incidencias.py       # Reporte y seguimiento de fallas de equipos e infraestructura
│   ├── catalogos.py         # CRUD de laboratorios, docentes, materias, gestiones y usuarios
│   ├── reportes.py          # Reportes estadísticos, exportación Excel (.xlsx) y auditoría
│   ├── static/
│   │   ├── css/app.css      # Hoja de estilos institucional, responsiva e imprimible
│   │   └── img/             # Escudos, fotografías UMSA y CREDITOS.md
│   └── templates/           # Plantillas Jinja2 organizadas por módulo
├── db/
│   ├── 01_schema.sql        # Extensiones, timerange, tablas, CHECK, EXCLUDE e índices
│   ├── 02_logica.sql        # Triggers, auditoría JSONB, vistas y fn_cumplimiento
│   └── datos_reales/
│       └── ssa_horarios_2026.txt
├── deploy/
│   ├── azure_crear_vm.sh    # Creación y gestión de la VM en Azure for Students
│   ├── gcp_crear_vm.sh      # Alternativa: VM e2-micro en Google Cloud
│   └── instalar_vm.sh       # Instalación idempotente (PostgreSQL, Waitress, nginx, cron, ufw)
├── docs/
│   ├── capturas/            # Capturas de pantalla (login, panel, horario, laboratorios)
│   ├── DESPLIEGUE.md
│   ├── DOCUMENTACION_TECNICA.md
│   └── BANCO_DE_PREGUNTAS.md
├── scripts/
│   ├── init_db.py           # Aplicación idempotente del esquema y alta de administrador
│   └── cargar_reales.py     # Importación de datos reales del SSA y cuentas docentes
├── tests/
│   ├── conftest.py          # Fixtures de pytest, base labs_umsa_test y cliente con CSRF
│   ├── datos_prueba.py      # Datos ficticios exclusivos para pruebas
│   ├── test_base_datos.py   # Pruebas directas sobre restricciones, triggers y funciones SQL
│   └── test_app.py          # Pruebas de integración web, permisos y seguridad
├── .env.example
├── cargar_datos_reales.sh
├── iniciar.sh
├── requirements.txt
└── README.md
```

## Créditos de imágenes

| Archivo | Obra | Autor | Licencia | Fuente |
| --- | --- | --- | --- | --- |
| `monoblock.jpg` | Edificio del Monoblock, Universidad Mayor de San Andrés | Julitatwa | CC BY-SA 4.0 | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Edificio_del_Monoblock,_Universidad_Mayor_de_San_Andr%C3%A9s.jpg) |
| `edificio-informatica.jpg` | Edificio de la Carrera de Informática de La UMSA | Lajlectora | CC BY-SA 4.0 | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Edificio_de_la_Carrera_de_Inform%C3%A1tica_de_La_Umsa.jpg) |
| `umsa-escudo.png` | Escudo de la Universidad Mayor de San Andrés | Autor desconocido | Dominio público | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Logo_Umsa.png) |
| `fcpn-escudo.png` | Escudo de la Facultad de Ciencias Puras y Naturales | UMSA / FCPN | Uso institucional | [Vicerrectorado UMSA](https://vicerrectorado.umsa.bo) |

Las fotografías se redujeron de tamaño para la web y se distribuyen bajo la misma licencia **CC BY-SA 4.0** (detalle en [`app/static/img/CREDITOS.md`](app/static/img/CREDITOS.md)).

## Autor

**[@Erickxdps](https://github.com/Erickxdps)** — Estudiante de la Carrera de Informática, Universidad Mayor de San Andrés (UMSA).
