# Sistema de Control de Uso de Laboratorios — Informática UMSA

Sistema web para el registro, control y auditoría del uso de los laboratorios de computación de la **Carrera de Informática** (Facultad de Ciencias Puras y Naturales, Universidad Mayor de San Andrés — La Paz, Bolivia). Desarrollado con **Flask** y **PostgreSQL** mediante consultas SQL explícitas con `psycopg 3` (sin ORM), delegando al motor de base de datos las reglas críticas de negocio: prevención de choques de horarios, reservas y sesiones mediante restricciones `EXCLUDE` (GiST) con rangos de horas, validaciones por triggers y auditoría automática en `JSONB`.

## Capturas

![Panel](docs/capturas/panel.png)

![Horario](docs/capturas/horario.png)

![Laboratorios](docs/capturas/laboratorios.png)

## Funcionalidades por rol

Todos los usuarios autenticados pueden consultar el estado actual de los laboratorios, reportar incidencias de equipos o infraestructura y cambiar su propia contraseña desde **Cambiar contraseña** (`/mi-cuenta`).

- **Docente (`docente`)**
  - Panel personal con resumen mensual, clases programadas del día e **ingreso rápido con un clic** (habilitado desde 20 minutos antes del inicio hasta el fin de la clase). Si una misma clase ocupa varios laboratorios simultáneamente (por ejemplo, `INF-323` en `LASIN 1` y `LASIN 2`), el ingreso rápido registra el uso en todos esos laboratorios dentro de una sola transacción.
  - Marcado de salida indicando cantidad de estudiantes asistentes y observaciones, o registro manual de usos (acotado a los últimos 2 días) con vinculación automática a su horario regular o reserva aprobada.
  - Consulta de su horario semanal y de su historial personal de registros de uso.
  - Solicitud y cancelación de reservas eventuales de laboratorio (reposiciones, exámenes, talleres).
- **Encargado de laboratorio (`encargado`)**
  - Tablero en vivo con indicadores del día y del mes, estado de ocupación por ambiente, agenda diaria y alerta de sesiones abiertas de días anteriores sin salida registrada.
  - Gestión de la bitácora completa de usos (registro para cualquier docente y fecha pasada o actual, y cierre de sesiones abiertas).
  - Administración del horario regular semanal (lunes a sábado, 06:45–22:00) en grilla visual imprimible.
  - Registro directo de reservas aprobadas y atención (aprobación, rechazo con respuesta o cancelación) de solicitudes pendientes.
  - Seguimiento y resolución de incidencias (`abierta`, `en_proceso`, `resuelta`).
  - Alta y edición de catálogos de laboratorios, docentes (incluyendo título académico `docente.titulo`) y materias. Los campos cuyo dato aún no se conozca (`laboratorio.ubicacion`, `laboratorio.capacidad`, `laboratorio.nro_equipos`, `docente.ci`, `docente.categoria` y `materia.semestre`) son opcionales.
  - Reportes por rango de fechas (uso por docente, ocupación por laboratorio, materias, días y porcentaje de cumplimiento del horario) con impresión y **exportación a Excel (`.xlsx`)**.
- **Administrador (`admin`)**
  - Todas las facultades del encargado de laboratorio.
  - Administración de gestiones académicas (`I/2026`, `II/2026`, etc.) y definición de la única gestión activa.
  - Administración de cuentas de usuario, asignación de roles y vinculación con fichas de docente.
  - Eliminación de registros de uso y de catálogos sin dependencias históricas.
  - Consulta de la bitácora de **auditoría** (altas, cambios con antes/después y bajas registradas por PostgreSQL).

## Reglas destacadas en el motor de base de datos

- **Prevención de solapamientos (`EXCLUDE USING gist`):** evita choques de horario, reservas vigentes y sesiones activas por laboratorio y por docente empleando el tipo personalizado `timerange` y `daterange` (gestiones sin fechas superpuestas).
- **Clases simultáneas en múltiples laboratorios:** una misma clase (misma materia y paralelo) puede dictarse en varios laboratorios a la vez (caso real `INF-323` en `LASIN 1` y `LASIN 2`). Para permitirlo sin perder el control contra choques reales de un docente, las restricciones `ex_horario_docente` y `ex_uso_docente` excluyen únicamente clases distintas mediante `(materia_id::text || '-' || paralelo) WITH <>` (y su equivalente con `coalesce` en `registro_uso`).
- **Validaciones y trazabilidad por triggers:** control de estado operativo del laboratorio, capacidad máxima (cuando está definida), docentes activos, prohibición de fechas futuras, sellado automático de resolución de incidencias y auditoría en `JSONB` excluyendo `password_hash`.

## Tecnologías

- **Backend:** Python 3.12, Flask 3.1, Werkzeug 3.1, Waitress 3.0 (servidor WSGI).
- **Base de datos:** PostgreSQL 14+ (`btree_gist`, `citext`, tipo `timerange`, restricciones `EXCLUDE`, triggers PL/pgSQL, vistas y función `fn_cumplimiento`) accedida con `psycopg 3` (`psycopg` 3.3) sin ORM.
- **Interfaz:** HTML5 con plantillas Jinja2 y CSS propio responsivo e imprimible (sin frameworks JS).
- **Reportes y configuración:** `openpyxl` 3.1 (exportación `.xlsx`), `python-dotenv` 1.2.
- **Pruebas:** `pytest` 9.2.

## Requisitos

- **Python 3.12** (con `venv`).
- **PostgreSQL 14 o superior** (con soporte de extensiones contrib `btree_gist` y `citext`).

## Instalación local paso a paso

1. **Crear y activar el entorno virtual e instalar dependencias:**

   ```bash
   python3.12 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Configurar las variables de entorno:**

   Copie el archivo de ejemplo `.env.example` a `.env` y ajuste la cadena de conexión (`DATABASE_URL`) y la clave secreta (`SECRET_KEY`):

   ```bash
   cp .env.example .env
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

3. **Crear el rol y las bases de datos en PostgreSQL:**

   Conéctese con un superusuario (por ejemplo, `sudo -u postgres psql`) y ejecute:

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

   Verifique en su archivo `.env` que el puerto, usuario y contraseña de `DATABASE_URL` coincidan con su instancia local (por ejemplo `5432` en una instalación estándar del sistema o `5433` si utiliza el clúster dedicado en `.pgdata`).

4. **Inicializar el esquema y crear el administrador:**

   ```bash
   python scripts/init_db.py --admin admin
   ```

   El asistente solicitará la contraseña del administrador (mínimo 8 caracteres). El comando aplica el esquema de forma idempotente; si desea borrar y recrear el esquema vacío antes de empezar, utilice `python scripts/init_db.py --reset --admin admin` y escriba `SI` cuando se solicite confirmación.

5. **Cargar los datos reales del SSA:**

   ```bash
   ./cargar_datos_reales.sh
   ```

   Este atajo ejecuta `scripts/cargar_reales.py` con las fechas oficiales del calendario académico UMSA 2026 (Res. H.C.U. N.º 500/2025) y una capacidad provisional de 55 estudiantes por laboratorio (anotada en la descripción como pendiente de confirmar con el encargado).

6. **Iniciar la aplicación:**

   ```bash
   ./iniciar.sh
   ```

   El script inicia el clúster local de PostgreSQL en `.pgdata` (si existiera), levanta el servidor Waitress y abre automáticamente `http://127.0.0.1:5080` en su navegador (puede cambiar el puerto definiendo la variable `PUERTO`, por ejemplo `PUERTO=5081 ./iniciar.sh`; se descartó el puerto `5060` porque Chrome y Edge lo bloquean).

## Datos reales cargados

El proyecto no incluye datos de demostración en la base principal. La información proviene del **Sistema de Seguimiento Académico (SSA)** de la Carrera de Informática UMSA (`db/datos_reales/ssa_horarios_2026.txt`) y se importa mediante `scripts/cargar_reales.py` (o `./cargar_datos_reales.sh`):

- **Gestiones académicas:** `I/2026` (`02/02/2026` al `20/06/2026`) y `II/2026` (`03/08/2026` al `18/12/2026`, marcada como activa), conforme al calendario académico UMSA 2026 (Res. H.C.U. N.º 500/2025).
- **Laboratorios (8):** `LASIN 1`, `LASIN 2`, `LASIN 3`, `P3-Lab1`, `P3-Lab2`, `P3-Lab3`, `P3-Lab4` y `P4-Lab1` (con capacidad provisional de 55, anotada como pendiente de confirmar).
- **Catálogos y horarios:** 23 docentes, 20 materias y 18 bloques de horario regular en laboratorio.
- **Integridad de fuente:** solo se registran los datos presentes en la fuente oficial; los campos no especificados en el SSA (CI, capacidad real, número de equipos, semestre y categoría docente) permanecen vacíos para completarse posteriormente.

## Cuentas de acceso

- **Administrador:** se crea manualmente con `python scripts/init_db.py --admin admin` (la contraseña se define al ejecutar el comando). Desde el menú **Usuarios** el administrador puede crear cuentas adicionales, incluidas las de **Encargado de laboratorio** (`encargado`).
- **Docentes:** al ejecutar `scripts/cargar_reales.py`, cada docente recibe automáticamente una cuenta con nombre de usuario formado por la inicial de su nombre y su primer apellido en minúsculas (por ejemplo, `mmorales`; en caso de colisión se añade la inicial del segundo apellido) y contraseña inicial **`labs2026`**. Cada docente debe cambiar su contraseña inicial en **Cambiar contraseña** (`/mi-cuenta`).

## Ejecución de pruebas

Las pruebas automatizadas (`71` pruebas) verifican tanto las restricciones y triggers directamente sobre PostgreSQL como el control de acceso, protección CSRF y flujos HTTP de Flask. Utilizan **datos ficticios propios** definidos en `tests/datos_prueba.py` sobre la base independiente `labs_umsa_test`, configurada mediante la variable de entorno `TEST_DATABASE_URL` (por defecto `postgresql://labs_app:labs_dev_2026@localhost:5433/labs_umsa_test`; ajústela si su servidor escucha en `5432` o tiene otra clave):

```bash
source .venv/bin/activate
export TEST_DATABASE_URL="postgresql://labs_app:CAMBIAR@localhost:5432/labs_umsa_test"
pytest
```

> Al iniciar la sesión de pruebas, `pytest` recrea automáticamente el esquema de `labs_umsa_test` y carga los datos ficticios de `tests/datos_prueba.py` sin afectar la base principal `labs_umsa`.

## Estructura de carpetas

```text
labs-umsa/
├── app/
│   ├── __init__.py          # Fábrica create_app(), CSRF, filtros Jinja2 y manejo de errores
│   ├── db.py                # Conexión psycopg 3 por petición, zona America/La_Paz y SAVEPOINT
│   ├── auth.py              # Inicio/cierre de sesión, cambio de clave y decoradores de rol
│   ├── formularios.py       # Validación de entradas y redirecciones internas seguras
│   ├── panel.py             # Tablero en vivo (gestores) y panel "Mi clase" (docentes)
│   ├── usos.py              # Bitácora de uso, ingreso rápido multi-laboratorio y salida
│   ├── horarios.py          # Grilla semanal y asignación de horario regular
│   ├── reservas.py          # Solicitud, aprobación, rechazo y cancelación de reservas
│   ├── incidencias.py       # Reporte y seguimiento de fallas de equipos e infraestructura
│   ├── catalogos.py         # CRUD de laboratorios, docentes, materias, gestiones y usuarios
│   ├── reportes.py          # Reportes estadísticos, exportación Excel y visor de auditoría
│   ├── static/css/app.css   # Hoja de estilos institucional, responsiva e imprimible
│   └── templates/           # Plantillas HTML (Jinja2) organizadas por módulo
├── db/
│   ├── 01_schema.sql        # Extensiones, tipo timerange, tablas, CHECK, EXCLUDE e índices
│   ├── 02_logica.sql        # Triggers de validación y auditoría JSONB, vistas y fn_cumplimiento
│   └── datos_reales/
│       └── ssa_horarios_2026.txt  # Horarios reales extraídos del SSA de Informática UMSA
├── deploy/
│   ├── gcp_crear_vm.sh      # Creación y gestión de VM e2-micro gratuita en Google Cloud
│   └── instalar_vm.sh       # Instalación idempotente en Ubuntu 24.04 (PostgreSQL, Waitress, nginx)
├── docs/
│   ├── capturas/            # Capturas de pantalla de la interfaz (panel, horario, laboratorios)
│   ├── DESPLIEGUE.md        # Guía paso a paso de despliegue en Google Cloud
│   ├── DOCUMENTACION_TECNICA.md
│   └── BANCO_DE_PREGUNTAS.md
├── scripts/
│   ├── init_db.py           # Aplicación idempotente del esquema y alta de administrador
│   └── cargar_reales.py     # Importación de datos reales del SSA y cuentas docentes
├── tests/
│   ├── conftest.py          # Fixtures de pytest, base labs_umsa_test y cliente con CSRF
│   ├── datos_prueba.py      # Datos ficticios usados exclusivamente por las pruebas
│   ├── test_base_datos.py   # Pruebas directas sobre restricciones, triggers y funciones SQL
│   └── test_app.py          # Pruebas de integración web, permisos por rol y seguridad
├── .env.example             # Plantilla de configuración de entorno
├── cargar_datos_reales.sh   # Atajo para cargar los datos reales del SSA 2026
├── iniciar.sh               # Script de arranque local con Waitress en el puerto 5080
├── requirements.txt         # Dependencias de Python con versiones fijas
└── README.md                # Este documento
```

## Despliegue en la nube

La carpeta `deploy/` automatiza el despliegue del sistema y de PostgreSQL en una máquina virtual **e2-micro** de **Google Cloud** (nivel gratuito *Always Free*, proyecto `proyecto-iam-515722`, zona `us-central1-a`, Ubuntu 24.04 LTS y disco `pd-standard` de 30 GB):

- **`deploy/gcp_crear_vm.sh`:** se ejecuta desde el equipo local con `gcloud` autenticado y ofrece los comandos `crear`, `subir`, `abrir-postgres`, `encender`, `apagar`, `estado` y `ssh`.
- **`deploy/instalar_vm.sh`:** se ejecuta dentro de la VM de forma idempotente; configura la zona horaria `America/La_Paz`, 1 GB de swap, PostgreSQL ajustado a 1 GB de RAM, usuario y base con contraseña aleatoria en `/opt/labs-umsa/.env`, servicio `systemd` con Waitress en `127.0.0.1:8000`, `nginx` como proxy inverso en el puerto 80, respaldo diario con `pg_dump` a las 03:00 (retención de 14 días) y cortafuegos `ufw`. Por defecto PostgreSQL escucha solo en `localhost`; si se indica `IP_PERMITIDA`, habilita el puerto `5432` exclusivamente para esa IP mediante `hostssl` y `scram-sha-256`.
- **Control de costos:** aunque la instancia `e2-micro` es gratuita, la IP pública externa puede generar un cobro mínimo de unos centavos mientras la VM permanece encendida. Se recomienda apagarla cuando no se utilice (`./deploy/gcp_crear_vm.sh apagar`) y configurar una alerta de presupuesto de **1 USD**.

Consulte el procedimiento completo en la guía de despliegue y en la documentación complementaria del proyecto:

- [Guía de despliegue](docs/DESPLIEGUE.md)
- [Documentación técnica](docs/DOCUMENTACION_TECNICA.md)
- [Banco de preguntas y consultas SQL](docs/BANCO_DE_PREGUNTAS.md)
