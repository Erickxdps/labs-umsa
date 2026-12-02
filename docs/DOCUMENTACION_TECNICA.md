# Documentación Técnica — Sistema de Control de Uso de Laboratorios

**Institución:** Carrera de Informática · Facultad de Ciencias Puras y Naturales (FCPN) · Universidad Mayor de San Andrés (UMSA)  
**Ubicación:** Monoblock Central, La Paz, Bolivia  
**Tecnologías principales:** Python, Flask 3.1, Waitress 3.0, nginx, PostgreSQL 14+ (PostgreSQL 16 en producción), psycopg 3, openpyxl

---

## 1. Objetivo y alcance

El **Sistema de Control de Uso de Laboratorios** tiene como objetivo registrar, controlar y auditar el aprovechamiento efectivo de los laboratorios de computación de la Carrera de Informática de la UMSA, garantizando la integridad de horarios, reservas y bitácoras desde el propio motor de base de datos.

### Alcance funcional implementado

- **Panel principal diferenciado por rol:** tablero en tiempo real para administradores y encargados (indicadores del día y del mes, alertas de registros abiertos de días anteriores, estado actual de cada laboratorio, agenda del día y reservas aprobadas) y panel operativo para docentes (clases en curso con marcado de salida, ingreso rápido con un clic a las clases del día, próximas reservas y resumen mensual).
- **Bitácora de uso de laboratorios:** registro de ingreso y salida (manual o rápido desde el horario), vinculación automática del uso a una clase regular o a una reserva aprobada, registro simultáneo en una sola transacción cuando una misma clase ocupa varios laboratorios, registro de tema, número de estudiantes y observaciones, además de consulta histórica con filtros por fecha, laboratorio y docente.
- **Horarios regulares:** gestión de asignaciones semanales (lunes a sábado, entre las 06:45 y las 22:00) por gestión académica, con visualización en grilla horaria (con acomodación automática de columnas para clases simultáneas al visualizar varios laboratorios) e impresión.
- **Reservas eventuales:** solicitud de laboratorios para actividades fuera del horario regular (exámenes, reposiciones, talleres), con flujo de aprobación, rechazo con respuesta y cancelación.
- **Incidencias:** reporte de fallas de hardware, software, red, sistema eléctrico, mobiliario u otros, vinculables opcionalmente a un registro de uso, con seguimiento de estado (`abierta`, `en_proceso`, `resuelta`) y documentación de la solución.
- **Catálogos institucionales:** administración de laboratorios, docentes, materias, gestiones académicas y cuentas de usuario.
- **Reportes y exportación:** indicadores de uso por docente, por laboratorio (incluyendo promedio de estudiantes y porcentaje de ocupación), por materia, por día de la semana y reporte de cumplimiento del horario regular, con exportación a archivo Excel (`.xlsx`) de cuatro hojas y opción de impresión.
- **Auditoría:** registro automático en base de datos de toda operación de alta, modificación o baja sobre las tablas operativas, con visor de cambios accesible para el administrador.

---

## 2. Arquitectura

El sistema sigue una arquitectura web de tres capas sin ORM: la lógica de presentación y flujo HTTP reside en **Flask**, las consultas se ejecutan mediante **SQL explícito con `psycopg 3`**, y las reglas críticas de negocio y trazabilidad se hacen cumplir directamente en **PostgreSQL**. En producción, **nginx** actúa como proxy inverso en el puerto `80` frente a **Waitress** (`127.0.0.1:8000`).

```mermaid
flowchart LR
    U["Navegador web (Docente / Encargado / Admin)"]
    N["Proxy inverso nginx (puerto 80 en VM)"]
    W["Servidor WSGI Waitress (127.0.0.1:8000 en VM / 5080 local)"]
    F["Aplicación Flask (8 Blueprints + Jinja2)"]
    V["Validación de formularios (app/formularios.py)"]
    D["Capa de datos (app/db.py · psycopg 3)"]
    X["Generador Excel (openpyxl)"]
    PG[("PostgreSQL 14+\n(Esquema, EXCLUDE/GiST, Triggers,\nVistas, fn_cumplimiento)")]

    U <-->|"HTTP / HTTPS"| N
    N <-->|"Proxy HTTP"| W
    W <--> F
    F --> V
    F --> D
    F --> X
    D <-->|"SQL explícito parametrizado\n(1 transacción por petición)"| PG
```

### Componentes principales

- **Capa de presentación (`app/templates/`, `app/static/css/app.css`):** plantillas Jinja2 renderizadas en servidor con hoja de estilos propia, soporte para impresión (`window.print()`) y diseño adaptable móvil.
- **Capa de aplicación (`app/`):** construida con la fábrica `create_app()` en `app/__init__.py`. Agrupa las rutas en ocho *Blueprints* (`auth`, `panel`, `catalogos`, `horarios`, `usos`, `reservas`, `incidencias` y `reportes`). En `app/formularios.py` se validan tipos, rangos y obligatoriedad para ofrecer mensajes claros antes de llegar a la base de datos.
- **Gestión de conexiones y transacciones (`app/db.py`):** abre a lo sumo una conexión por petición HTTP (almacenada en `flask.g` con `row_factory=dict_row`). Al finalizar la petición (`teardown_appcontext`), confirma la transacción si no hubo excepciones no controladas o la revierte en caso contrario. Las escrituras mediante `execute()` se envuelven en un `SAVEPOINT` (`with db.transaction():`) para que un error controlado del motor (por ejemplo, un choque de horario) no invalide la transacción de la petición.
- **Capa de persistencia (`db/`):** servidor PostgreSQL (en ejecución local o en una máquina virtual Ubuntu 24.04 LTS en Azure), donde residen la definición de tablas, índices, restricciones de exclusión, triggers, vistas y funciones SQL/PLpgSQL.

---

## 3. Roles y permisos

El sistema define tres roles en `usuario.rol` (y en el diccionario `ROLES` de `app/auth.py`):

- **`admin` (Administrador):** control total del sistema, incluyendo gestiones académicas, usuarios, eliminaciones definitivas y consulta de auditoría.
- **`encargado` (Encargado de laboratorio):** operación diaria de laboratorios, horarios, bitácora, reservas, incidencias, catálogos operativos y reportes. Junto con `admin`, conforma el grupo de gestión verificado mediante `es_gestor()`.
- **`docente` (Docente):** vinculado obligatoriamente a un registro en la tabla `docente` (`usuario.docente_id`). Opera sobre sus propias clases, registros de uso y reservas, y puede reportar incidencias y consultar laboratorios.

El control de acceso se aplica mediante los decoradores `@login_required` y `@roles(...)` (que redirigen a `/login` si no hay sesión o a `/` con mensaje de error si el rol no está autorizado), complementados con verificaciones explícitas (`es_gestor()`, `puede_tocar()`, `abort(403)` y `abort(404)`).

| Módulo / Acción | `admin` | `encargado` | `docente` | Mecanismo en código |
| :--- | :---: | :---: | :---: | :--- |
| **Autenticación** (`/login`, `/logout`, `/mi-cuenta`) | Sí | Sí | Sí | `/mi-cuenta` requiere `@login_required`. |
| **Panel principal** (`/`) | Tablero en vivo | Tablero en vivo | Panel «Mi clase» | `@login_required`; bifurca según `g.user["rol"] == "docente"`. |
| **Bitácora — Ver listado y detalle** (`/usos/`, `/usos/<id>`) | Todos | Todos | Solo los propios | `@login_required`; filtra por `docente_id` y verifica `puede_tocar()` (`404` si es ajeno). |
| **Bitácora — Registrar uso** (`/usos/nuevo`) | Cualquier docente y fecha ≤ hoy | Cualquier docente y fecha ≤ hoy | Solo a su nombre y últimos 2 días | `@login_required`; fuerza `docente_id = g.user["docente_id"]` y ventana de 2 días. |
| **Bitácora — Ingreso rápido** (`/usos/ingreso/<horario_id>`) | Cualquier horario | Cualquier horario | Solo horarios propios | `@login_required`; `404` si el horario pertenece a otro docente. Registra todos los laboratorios de la misma clase en una sola transacción. |
| **Bitácora — Marcar salida** (`/usos/<id>/salida`) | Todos | Todos | Solo los propios | `@login_required` y `puede_tocar()`. |
| **Bitácora — Eliminar registro** (`/usos/<id>/eliminar`) | Sí | No | No | `@roles("admin")`. |
| **Horarios — Ver grilla** (`/horarios/`) | Todos (por lab o docente) | Todos (por lab o docente) | Por lab o su propio horario | `@login_required`; oculta selector de otros docentes al rol `docente`. |
| **Horarios — Crear, editar, eliminar** (`/horarios/nuevo`, `/editar`, `/eliminar`) | Sí | Sí | No | `@roles("admin", "encargado")`. |
| **Reservas — Ver listado** (`/reservas/`) | Todas | Todas | Solo las propias | `@login_required`; filtra por `docente_id` si es `docente`. |
| **Reservas — Crear solicitud** (`/reservas/nueva`) | Aprobada al crear (cualquier docente) | Aprobada al crear (cualquier docente) | Pendiente (solo a su nombre) | `@login_required`; estado `aprobada` si `es_gestor()`, si no `pendiente`. |
| **Reservas — Aprobar / Rechazar** (`/reservas/<id>/aprobar\|rechazar`) | Sí | Sí | No (`403`) | `@login_required` + `if not es_gestor(): abort(403)`. |
| **Reservas — Cancelar** (`/reservas/<id>/cancelar`) | Todas | Todas | Solo las propias | `@login_required` + `es_gestor()` o `r["docente_id"] == g.user["docente_id"]`. |
| **Incidencias — Ver y reportar** (`/incidencias/`, `/incidencias/nueva`) | Sí | Sí | Sí | `@login_required`. |
| **Incidencias — Cambiar estado / resolver** (`/incidencias/<id>/estado`) | Sí | Sí | No | `@roles("admin", "encargado")`. |
| **Laboratorios — Ver listado** (`/laboratorios`) | Sí | Sí | Sí | `@login_required`. |
| **Laboratorios — Crear / Editar** (`/laboratorios/nuevo`, `/editar`) | Sí | Sí | No | `@roles("admin", "encargado")`. |
| **Laboratorios — Eliminar** (`/laboratorios/<id>/eliminar`) | Sí | No | No | `@roles("admin")`. |
| **Docentes y Materias — Listar, crear, editar** | Sí | Sí | No | `@roles("admin", "encargado")`. |
| **Docentes y Materias — Eliminar** | Sí | No | No | `@roles("admin")`. |
| **Gestiones académicas** (`/gestiones`, activar, eliminar) | Sí | No | No | `@roles("admin")`. |
| **Usuarios** (`/usuarios`, crear, editar) | Sí* | No | No | `@roles("admin")`. *Impide quitarse a sí mismo el rol `admin` o desactivarse. |
| **Reportes y descarga Excel** (`/reportes/`, `/reportes/excel`) | Sí | Sí | No | `@roles("admin", "encargado")`. |
| **Auditoría** (`/reportes/auditoria`) | Sí | No | No | `@roles("admin")`. |

---

## 4. Modelo de datos

El esquema utiliza PostgreSQL 14+ con las extensiones `btree_gist` (para combinar operadores de igualdad `=` y desigualdad `<>` con rangos en índices GiST) y `citext` (cadenas insensibles a mayúsculas/minúsculas para correos y nombres de usuario), además del tipo de rango personalizado `timerange` (`RANGE (subtype = time)`).

### Diagrama Entidad-Relación

```mermaid
erDiagram
    LABORATORIO {
        serial id PK
        varchar codigo UK
        varchar nombre
        varchar ubicacion
        smallint capacidad
        smallint nro_equipos
        varchar estado
        text descripcion
        timestamptz creado_en
    }

    DOCENTE {
        serial id PK
        varchar ci UK
        varchar titulo
        varchar nombres
        varchar apellidos
        citext email UK
        varchar telefono
        varchar categoria
        boolean activo
        timestamptz creado_en
    }

    MATERIA {
        serial id PK
        varchar sigla UK
        varchar nombre
        smallint semestre
        boolean activa
    }

    GESTION {
        serial id PK
        varchar nombre UK
        date fecha_inicio
        date fecha_fin
        boolean activa
    }

    USUARIO {
        serial id PK
        citext username UK
        varchar nombre
        varchar password_hash
        varchar rol
        int docente_id FK, UK
        boolean activo
        timestamptz ultimo_acceso
        timestamptz creado_en
    }

    HORARIO {
        serial id PK
        int gestion_id FK
        int laboratorio_id FK
        int docente_id FK
        int materia_id FK
        varchar paralelo
        smallint dia_semana
        time hora_inicio
        time hora_fin
    }

    RESERVA {
        serial id PK
        int laboratorio_id FK
        int docente_id FK
        int materia_id FK
        date fecha
        time hora_inicio
        time hora_fin
        varchar motivo
        varchar estado
        varchar respuesta
        int solicitado_por FK
        int atendido_por FK
        timestamptz creado_en
    }

    REGISTRO_USO {
        serial id PK
        int laboratorio_id FK
        int docente_id FK
        int materia_id FK
        int horario_id FK
        int reserva_id FK
        varchar paralelo
        date fecha
        time hora_ingreso
        time hora_salida
        smallint nro_estudiantes
        varchar tema
        text observaciones
        int registrado_por FK
        timestamptz creado_en
    }

    INCIDENCIA {
        serial id PK
        int laboratorio_id FK
        int registro_uso_id FK
        varchar nro_equipo
        varchar tipo
        varchar prioridad
        text descripcion
        varchar estado
        text solucion
        int reportado_por FK
        timestamptz fecha_reporte
        timestamptz fecha_resolucion
    }

    AUDITORIA {
        bigserial id PK
        varchar tabla
        char operacion
        int registro_id
        jsonb antes
        jsonb despues
        varchar usuario
        timestamptz fecha
    }

    DOCENTE ||--o| USUARIO : "se vincula a"
    GESTION ||--o{ HORARIO : "contiene (CASCADE)"
    LABORATORIO ||--o{ HORARIO : "asigna (RESTRICT)"
    DOCENTE ||--o{ HORARIO : "dicta (RESTRICT)"
    MATERIA ||--o{ HORARIO : "pertenece a (RESTRICT)"

    LABORATORIO ||--o{ RESERVA : "se reserva (RESTRICT)"
    DOCENTE ||--o{ RESERVA : "usa (RESTRICT)"
    MATERIA |o--o{ RESERVA : "asocia (RESTRICT)"
    USUARIO |o--o{ RESERVA : "solicita / atiende"

    LABORATORIO ||--o{ REGISTRO_USO : "registra (RESTRICT)"
    DOCENTE ||--o{ REGISTRO_USO : "imparte (RESTRICT)"
    MATERIA |o--o{ REGISTRO_USO : "corresponde a (RESTRICT)"
    HORARIO |o--o{ REGISTRO_USO : "origina (SET NULL)"
    RESERVA |o--o{ REGISTRO_USO : "origina (SET NULL)"
    USUARIO |o--o{ REGISTRO_USO : "registra"

    LABORATORIO ||--o{ INCIDENCIA : "presenta (RESTRICT)"
    REGISTRO_USO |o--o{ INCIDENCIA : "detecta en (SET NULL)"
    USUARIO |o--o{ INCIDENCIA : "reporta"
```

### Descripción de tablas

1. **`laboratorio`:** catálogo de ambientes físicos (por ejemplo `LASIN 1`, `LASIN 2`, `LASIN 3`, `P3-Lab1`, `P3-Lab2`, `P3-Lab3`, `P3-Lab4`, `P4-Lab1`). Almacena código único (`codigo`), nombre, estado (`operativo`, `mantenimiento`, `cerrado`) y descripción técnica. Los campos `ubicacion`, `capacidad` y `nro_equipos` son **opcionales** (`NULL` permitido) para registrar ambientes incluso cuando el dato físico exacto esté pendiente de confirmación por el encargado.
2. **`docente`:** padrón de docentes y auxiliares con nombres y apellidos obligatorios, además del campo opcional **`titulo`** (`varchar(10)`, como `Lic.`, `Ing.`, `M.Sc.` o `Ph.D.`). Los campos `ci` (único cuando se registra), `email` (único, `citext`), `telefono` y `categoria` (`titular`, `interino`, `invitado`, `auxiliar`) son **opcionales**; incluye también la bandera `activo`.
3. **`materia`:** catálogo de asignaturas de la carrera con sigla única (por ejemplo `INF-311`, `INF-323`), nombre, campo opcional `semestre` (1 a 10) y bandera `activa`.
4. **`gestion`:** periodos académicos (por ejemplo `I/2026`, `II/2026`) con nombre único, rango de fechas y bandera `activa`. Al eliminar una gestión se eliminan en cascada sus registros en `horario` (`ON DELETE CASCADE`).
5. **`usuario`:** cuentas de acceso al sistema con `username` único (`citext`), nombre completo, `password_hash`, `rol`, relación opcional uno a uno con `docente` (`docente_id UNIQUE REFERENCES docente(id) ON DELETE RESTRICT`), estado `activo` y `ultimo_acceso`.
6. **`horario`:** asignación semanal recurrente dentro de una gestión académica. Relaciona `gestion`, `laboratorio`, `docente` y `materia` con `paralelo`, `dia_semana` (1 = lunes a 6 = sábado), `hora_inicio` y `hora_fin`. Una misma clase (`materia_id` + `paralelo`) puede tener varias filas simultáneas en distintos laboratorios.
7. **`reserva`:** solicitudes eventuales para una fecha específica. Incluye `laboratorio_id`, `docente_id`, `materia_id` (opcional), `fecha`, franja horaria, `motivo`, `estado` (`pendiente`, `aprobada`, `rechazada`, `cancelada`), `respuesta` y referencias a los usuarios `solicitado_por` y `atendido_por`.
8. **`registro_uso`:** bitácora efectiva de uso de laboratorios. Registra `laboratorio_id`, `docente_id`, `materia_id` (opcional), `horario_id` (`ON DELETE SET NULL`), `reserva_id` (`ON DELETE SET NULL`), `paralelo`, `fecha`, `hora_ingreso`, `hora_salida` (nula mientras la sesión sigue en curso), `nro_estudiantes`, `tema`, `observaciones` y `registrado_por`.
9. **`incidencia`:** fallas reportadas en equipos o infraestructura de un laboratorio, con referencia opcional al `registro_uso` donde se detectó (`ON DELETE SET NULL`), `nro_equipo`, `tipo`, `prioridad`, `descripcion`, `estado`, `solucion`, `reportado_por`, `fecha_reporte` y `fecha_resolucion`.
10. **`auditoria`:** bitácora inmutable de cambios con identificador `bigserial`, nombre de `tabla`, `operacion` (`I`, `U`, `D`), `registro_id`, instantáneas `antes` y `despues` en formato `jsonb`, `usuario` responsable y `fecha`.

Además de los índices implícitos por claves primarias, únicas y restricciones `EXCLUDE`, `db/01_schema.sql` define once índices B-tree (varios de ellos parciales) sobre fechas, docentes, usos abiertos (`WHERE hora_salida IS NULL`), vínculos con horario/reserva, incidencias no resueltas y consultas de auditoría.

---

## 5. Reglas de negocio implementadas en el motor

Las reglas críticas se implementan directamente en PostgreSQL y no únicamente en Python por tres motivos: garantizan consistencia incluso si se insertan datos fuera de la aplicación web (por ejemplo desde `psql` o scripts de carga), eliminan condiciones de carrera bajo acceso concurrente mediante bloqueos e índices del motor, y centralizan la lógica de integridad en un solo lugar.

### Uso de `timerange` semiabierto `[)` y `GiST` con `btree_gist`

PostgreSQL no incluye un tipo de rango nativo para `TIME`, por lo que `db/01_schema.sql` define `CREATE TYPE timerange AS RANGE (subtype = time)`. Al construir `timerange(inicio, fin)` sin tercer argumento, PostgreSQL aplica límites semiabiertos `[inicio, fin)`:

- **Clases contiguas permitidas:** un bloque `[06:45, 08:00)` y otro `[08:00, 10:00)` **no** se solapan (`&&` evalúa a `false`), permitiendo programar sesiones consecutivas sin falsos conflictos.
- **Usos en curso bloqueantes:** en `registro_uso`, si `hora_salida` es `NULL`, `timerange(hora_ingreso, NULL)` produce el rango abierto `[hora_ingreso, ∞)`, bloqueando automáticamente el laboratorio y al docente (para otras clases) durante el resto del día hasta que se registre la salida, mientras permite registros previos a `hora_ingreso`.
- **Extensión `btree_gist`:** los índices GiST soportan nativamente el operador de solapamiento `&&` sobre rangos, pero no los operadores escalares `=` y `<>` sobre tipos como `int`, `smallint`, `date` o `text`. La extensión `btree_gist` habilita combinar `=`, `<>` y `&&` dentro de una misma restricción `EXCLUDE USING gist`.

### Regla de una misma clase en varios laboratorios

En la operación real de la Carrera de Informática (por ejemplo, `INF-323` Aprendizaje Automático, paralelo `A`, asignado en el SSA a `LASIN 1 y LASIN 2` los martes y jueves de 08:00 a 10:00), un mismo docente dicta una **misma clase** repartida simultáneamente en dos o más laboratorios.

- En `horario`, la restricción `ex_horario_docente` incluye `(materia_id::text || '-' || paralelo) WITH <>`: impide que un docente dicte dos clases **distintas** a la misma hora, pero permite que la misma pareja `(materia_id, paralelo)` ocupe varios laboratorios simultáneamente.
- En `registro_uso`, la restricción `ex_uso_docente` aplica el mismo principio mediante `(coalesce(materia_id, 0)::text || '-' || coalesce(paralelo, '')) WITH <>`.
- En la capa web (`app/usos.py`, función `ingreso_rapido()`), cuando el usuario marca el ingreso rápido a un bloque de horario, la aplicación consulta todas las filas de `horario` que comparten `gestion_id`, `docente_id`, `materia_id`, `paralelo`, `dia_semana` y `hora_inicio`, e inserta los registros de uso correspondientes a todos esos laboratorios dentro de una **única transacción** (`with get_db().transaction():`), asignando el conteo inicial de estudiantes al laboratorio desde el cual se disparó la acción y `0` a los demás (actualizable luego al marcar la salida).

### Restricciones `EXCLUDE` (GiST)

| Restricción | Tabla | Regla que garantiza |
| :--- | :--- | :--- |
| `ex_gestion_fechas` | `gestion` | `daterange(fecha_inicio, fecha_fin, '[]') WITH &&`: impide que dos gestiones académicas compartan días (evitando que choques de horario entre gestiones se pasen por alto). |
| `ex_horario_lab` | `horario` | `gestion_id =`, `laboratorio_id =`, `dia_semana =`, `timerange(hora_inicio, hora_fin) &&`: impide asignar dos clases solapadas en el mismo laboratorio y día dentro de la misma gestión. |
| `ex_horario_docente` | `horario` | `gestion_id =`, `docente_id =`, `dia_semana =`, `(materia_id::text \|\| '-' \|\| paralelo) <>`, `timerange(hora_inicio, hora_fin) &&`: impide asignar a un mismo docente dos clases **distintas** de forma simultánea, permitiendo que una misma clase ocupe varios laboratorios a la vez. |
| `ex_reserva_lab` | `reserva` | `laboratorio_id =`, `fecha =`, `timerange(hora_inicio, hora_fin) &&` con condición parcial `WHERE (estado IN ('pendiente', 'aprobada'))`: evita solapamiento de reservas vigentes en un laboratorio, sin que reservas rechazadas o canceladas bloqueen la franja. |
| `ex_reserva_docente` | `reserva` | `docente_id =`, `fecha =`, `timerange(hora_inicio, hora_fin) &&` con `WHERE (estado IN ('pendiente', 'aprobada'))`: evita que un docente tenga dos reservas vigentes simultáneas. |
| `ex_uso_lab` | `registro_uso` | `laboratorio_id =`, `fecha =`, `timerange(hora_ingreso, hora_salida) &&`: impide registrar dos usos solapados en el mismo laboratorio (incluyendo sesiones abiertas sin hora de salida). |
| `ex_uso_docente` | `registro_uso` | `docente_id =`, `fecha =`, `(coalesce(materia_id, 0)::text \|\| '-' \|\| coalesce(paralelo, '')) <>`, `timerange(hora_ingreso, hora_salida) &&`: impide que un docente figure dando dos clases **distintas** al mismo tiempo, permitiendo la misma clase repartida en varios laboratorios. |

### Índice único parcial

- **`ux_gestion_una_activa`** (`CREATE UNIQUE INDEX ON gestion (activa) WHERE activa`): garantiza que a lo sumo exista **una sola** gestión marcada como `activa = true` en toda la tabla, permitiendo múltiples gestiones históricas con `activa = false`.

### Restricciones `CHECK`

En las columnas opcionales, las restricciones `CHECK` admiten `NULL` y validan el dominio únicamente cuando el dato está presente.

- **`laboratorio`:** `capacidad BETWEEN 1 AND 200` (opcional), `nro_equipos BETWEEN 0 AND 200` (opcional), `estado IN ('operativo', 'mantenimiento', 'cerrado')`.
- **`docente`:** `categoria IN ('titular', 'interino', 'invitado', 'auxiliar')` (opcional).
- **`materia`:** `semestre BETWEEN 1 AND 10` (opcional).
- **`gestion`:** `fecha_fin > fecha_inicio`.
- **`usuario`:** `rol IN ('admin', 'encargado', 'docente')` y `rol <> 'docente' OR docente_id IS NOT NULL` (todo usuario con rol docente debe estar enlazado a su ficha en `docente`).
- **`horario`:** `dia_semana BETWEEN 1 AND 6`, `hora_fin > hora_inicio` y `hora_inicio >= '06:45' AND hora_fin <= '22:00'`.
- **`reserva`:** `estado IN ('pendiente', 'aprobada', 'rechazada', 'cancelada')` y `hora_fin > hora_inicio`.
- **`registro_uso`:** `nro_estudiantes >= 0`, `hora_salida IS NULL OR hora_salida > hora_ingreso` y `ck_uso_origen_unico` (`num_nonnulls(horario_id, reserva_id) <= 1`: un uso proviene del horario regular, de una reserva o es eventual, nunca de ambos).
- **`incidencia`:** `tipo IN ('hardware', 'software', 'red', 'electrico', 'mobiliario', 'otro')`, `prioridad IN ('baja', 'media', 'alta')`, `estado IN ('abierta', 'en_proceso', 'resuelta')`, `(estado = 'resuelta') = (fecha_resolucion IS NOT NULL)` y `fecha_resolucion IS NULL OR fecha_resolucion >= fecha_reporte`.
- **`auditoria`:** `operacion IN ('I', 'U', 'D')`.

### Triggers implementados en `db/02_logica.sql`

1. **`tg_validar_uso` → `fn_validar_uso()` (`BEFORE INSERT OR UPDATE ON registro_uso`):**
   - Comprueba que el laboratorio esté en estado `operativo` (al insertar o al cambiar de laboratorio).
   - Si `laboratorio.capacidad` no es nula (`v_lab.capacidad IS NOT NULL`), comprueba que `nro_estudiantes` no exceda dicha capacidad.
   - Impide registrar usos con `fecha > current_date` (no se implementa como `CHECK` porque `current_date` no es una función inmutable).
   - Verifica que el docente esté `activo` (al insertar o al cambiar de docente).
   - Ante incumplimiento lanza una excepción con `ERRCODE = 'check_violation'` y un mensaje redactado para el usuario final.
2. **`tg_validar_reserva` → `fn_validar_reserva()` (`BEFORE INSERT OR UPDATE ON reserva`):**
   - Como las restricciones `EXCLUDE` solo operan sobre una misma tabla, este trigger valida el cruce entre tablas: para reservas en estado `pendiente` o `aprobada`, consulta `horario` unido con `gestion` y verifica que ni el laboratorio ni el docente tengan una clase regular en esa fecha, día ISO (`isodow`) y rango `timerange`. Si existe cruce, lanza `ERRCODE = 'exclusion_violation'` indicando la materia, paralelo y horario en conflicto.
3. **`tg_validar_horario_reserva` → `fn_validar_horario_reserva()` (`BEFORE INSERT OR UPDATE ON horario`):**
   - Valida el sentido inverso: al crear o modificar una clase en `horario`, verifica que no choque con reservas `pendiente` o `aprobada` vigentes entre `greatest(g.fecha_inicio, current_date)` y `g.fecha_fin` para ese laboratorio o docente. Lanza `ERRCODE = 'exclusion_violation'`.
4. **`tg_incidencia_fecha` → `fn_incidencia_fecha()` (`BEFORE INSERT OR UPDATE ON incidencia`):**
   - Sella automáticamente `fecha_resolucion := now()` cuando el estado pasa a `resuelta` y la fecha está vacía, o la restablece a `NULL` si la incidencia se reabre, manteniendo coherencia con la restricción `CHECK` de la tabla.
5. **`tg_auditar` → `fn_auditar()` (`AFTER INSERT OR UPDATE OR DELETE`):**
   - Instalado dinámicamente sobre las 9 tablas operativas (`laboratorio`, `docente`, `materia`, `gestion`, `horario`, `reserva`, `registro_uso`, `incidencia` y `usuario`). Su comportamiento se detalla en la sección 7.

En `app/db.py`, la función `mensaje_error()` intercepta las excepciones de `psycopg` y traduce los nombres de restricción (`MENSAJES_RESTRICCION`), claves foráneas, duplicados y mensajes de triggers a avisos claros en la interfaz web.

---

## 6. Vistas y función `fn_cumplimiento`

### Vistas (`db/02_logica.sql`)

Las vistas componen el nombre del docente con `concat_ws(' ', d.titulo, d.nombres, d.apellidos)`, mostrando su título académico cuando está registrado sin generar espacios sobrantes si es nulo.

- **`v_uso_detalle`:** proyecta cada registro de `registro_uso` junto con datos legibles de `laboratorio`, `docente` y `materia` (`LEFT JOIN`). Calcula dos columnas derivadas:
  - `minutos`: duración entera de la sesión mediante `(extract(epoch FROM hora_salida - hora_ingreso) / 60)::int` cuando `hora_salida` no es nula.
  - `origen`: `'regular'` si tiene `horario_id`, `'reserva'` si tiene `reserva_id`, o `'eventual'` en caso contrario.
- **`v_horario_detalle`:** une `horario` con `gestion`, `laboratorio`, `docente` y `materia`, traduciendo `dia_semana` (1–6) al nombre del día en español (`Lunes` a `Sábado`). Se utiliza en la grilla semanal y en la agenda diaria de los paneles.
- **`v_estado_laboratorios`:** muestra todos los laboratorios y, mediante `LEFT JOIN` a `registro_uso` filtrando por `fecha = current_date AND hora_salida IS NULL`, indica si el ambiente se encuentra ocupado en este momento (docente, sigla, hora de ingreso y estudiantes), además de contabilizar `incidencias_abiertas` (`estado <> 'resuelta'`).

### Función `fn_cumplimiento(p_desde date, p_hasta date)`

Calcula, para un rango de fechas, cuántas clases regulares del horario correspondía dictar a cada docente frente a cuántas fueron efectivamente registradas en `registro_uso`:

1. **Serie de días (`CTE dias`):** genera todas las fechas calendario entre `p_desde` y `p_hasta` con `generate_series(p_desde, p_hasta, interval '1 day')`.
2. **Sesiones esperadas (`CTE esperadas`):** cruza `horario` con `gestion` y `dias`, conservando cada fecha que caiga dentro de `[g.fecha_inicio, g.fecha_fin]` y cuyo día de semana ISO (`extract(isodow FROM dias.fecha)`) coincida con `h.dia_semana`. Solo incluye sesiones ya concluidas (`dias.fecha < current_date` o `dias.fecha = current_date AND h.hora_fin <= localtime`), evitando penalizar clases futuras o todavía en curso.
3. **Cruce con la bitácora:** realiza un `LEFT JOIN LATERAL` sobre `registro_uso` buscando coincidencia por `horario_id` y `fecha` con `LIMIT 1`, asegurando que una misma sesión programada se contabilice como máximo una vez en `registradas`.
4. **Agregación:** agrupa por docente y devuelve `docente_id`, `docente` (`concat_ws(' ', d.titulo, d.nombres, d.apellidos)`), `programadas`, `registradas` y `porcentaje` (`round(100.0 * count(u.id) / nullif(count(*), 0), 1)`), ordenado ascendentemente por porcentaje (`NULLS LAST`) y alfabéticamente por docente.

---

## 7. Auditoría

La trazabilidad de cambios se gestiona de forma transparente mediante la tabla `auditoria` y la función trigger `fn_auditar()`.

- **Identificación del usuario de aplicación:** como la aplicación se conecta a PostgreSQL con un único rol de base de datos, `app/db.py` ejecuta al abrir cada conexión en `get_db()`:
  ```sql
  SELECT set_config('app.usuario', %s, false)
  ```
  pasando `session.get("username") or "anonimo"`. De manera análoga, `scripts/init_db.py` fija `'init_db'` y `scripts/cargar_reales.py` fija `'carga_ssa'`. Dentro de `fn_auditar()`, el motor recupera el autor con `coalesce(nullif(current_setting('app.usuario', true), ''), session_user)`, utilizando el usuario de sesión de PostgreSQL como respaldo si alguien modifica datos directamente desde la consola SQL.
- **Exclusión de `password_hash`:** antes de persistir las instantáneas `antes` y `despues` en JSONB, el trigger elimina explícitamente la clave sensible mediante `to_jsonb(OLD) - 'password_hash'` y `to_jsonb(NEW) - 'password_hash'`. Como defensa en profundidad, el visor `/reportes/auditoria` en `app/reportes.py` también excluye `password_hash` al calcular el detalle de cambios.
- **Filtrado de ruido por inicio de sesión y registro de cambios de clave:** en operaciones `UPDATE`, si `(v_old - 'ultimo_acceso') = (v_new - 'ultimo_acceso')` y el `password_hash` no cambió (`IS NOT DISTINCT FROM`), el trigger retorna sin insertar fila; de este modo los inicios de sesión cotidianos no saturan la bitácora. Si la contraseña sí fue modificada, el cambio **sí** se registra como operación `U`, sin exponer el hash anterior ni el nuevo.
- **Consulta:** disponible únicamente para el rol `admin` en `/reportes/auditoria`, con filtros por tabla y fecha desde (por defecto los últimos 7 días, límite de 300 registros) y cálculo de diferencia campo a campo para actualizaciones.

---

## 8. Seguridad

- **Almacenamiento de contraseñas:** las claves nunca se guardan en texto plano; se generan y verifican con `werkzeug.security.generate_password_hash` y `check_password_hash`. Se exige una longitud mínima de 8 caracteres al crear o editar usuarios (`app/catalogos.py`), al cambiar la propia contraseña (`app/auth.py`) y al crear un administrador por consola (`scripts/init_db.py --admin`).
- **Cuentas iniciales:** la cuenta de administrador se crea explícitamente mediante `python scripts/init_db.py --admin admin`, que solicita la contraseña sin mostrarla en pantalla (`getpass`). Las cuentas de docentes generadas por `scripts/cargar_reales.py` reciben la contraseña inicial `labs2026` (configurable mediante `--clave-inicial`) y deben cambiarla desde «Cambiar contraseña» (`/mi-cuenta`).
- **Protección CSRF:** `app/__init__.py` genera un token aleatorio por sesión (`secrets.token_urlsafe(32)`) expuesto a las plantillas mediante `csrf_token()`. Un gancho `@app.before_request` intercepta todas las peticiones `POST` y responde con HTTP `400` si el campo `csrf` del formulario falta o no coincide con el de la sesión (solo desactivable en entornos de prueba con `TESTING_NO_CSRF`).
- **Gestión de sesiones:**
  - Al autenticarse en `/login` se llama a `session.clear()` antes de asignar `uid` y `username`, mitigando fijación de sesión; el cierre de sesión (`/logout`) se realiza exclusivamente por `POST` protegido por CSRF y ejecuta `session.clear()`.
  - Las cookies de sesión se configuran con `PERMANENT_SESSION_LIFETIME = 8 horas`, `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SAMESITE = "Lax"` y `SESSION_COOKIE_SECURE` habilitado mediante la variable de entorno `SESSION_COOKIE_SECURE=1` cuando se sirve por HTTPS.
  - En cada petición (`auth.cargar_usuario`), se revalida que el usuario exista y siga `activo = true`; en caso contrario se limpia la sesión de inmediato.
- **Redirecciones seguras:** la función `destino_seguro()` en `app/formularios.py` valida el parámetro `next` del login y los campos `volver` de formularios, permitiendo únicamente rutas internas que comiencen con `/`, que no inicien con `//` y que no contengan `\`, previniendo ataques de *open redirect*.
- **Prevención de inyección SQL:** todas las consultas a PostgreSQL utilizan parámetros enlazados (`%s` o `%(nombre)s`) a través de `psycopg 3`. En la única sentencia que interpola un nombre de tabla (`catalogos.eliminar()`), dicho identificador proviene exclusivamente de literales internos fijos en el código fuente.
- **Consistencia de zona horaria (`America/La_Paz`):** dado que las máquinas virtuales en la nube suelen operar en UTC, el sistema fuerza la hora de Bolivia en todas las capas:
  - En el sistema operativo y PostgreSQL de la VM: `deploy/instalar_vm.sh` configura `timedatectl set-timezone America/La_Paz` y fija `timezone = 'America/La_Paz'` y `log_timezone = 'America/La_Paz'` en `conf.d/labs-umsa.conf`.
  - En la base de datos: `scripts/init_db.py` ejecuta `ALTER DATABASE ... SET timezone = 'America/La_Paz'`.
  - En cada conexión: `app/db.py` (`get_db()`), `scripts/cargar_reales.py` y `tests/conftest.py` ejecutan `SET TIME ZONE 'America/La_Paz'`, asegurando que `current_date`, `localtime` y `now()` reflejen la hora local boliviana.
  - En Python: `app/db.py` (`ahora()`) emplea `ZoneInfo("America/La_Paz")`.

---

## 9. Carga de datos reales

El sistema ya no incluye datos de demostración ni la opción `--demo` en `scripts/init_db.py`. La base de datos de operación se alimenta con **datos reales** extraídos del Sistema de Seguimiento Académico (SSA) de Informática UMSA (`ssainformatica.umsa.bo > Inscripciones > Horarios`, Pensum 2023 AJUSTADO), conservados en `db/datos_reales/ssa_horarios_2026.txt`.

### Proceso de inicialización y carga

1. **Esquema y cuenta de administrador (`scripts/init_db.py`):**
   - `python scripts/init_db.py` aplica `db/01_schema.sql` y `db/02_logica.sql` de forma idempotente (sin borrar datos existentes).
   - `python scripts/init_db.py --reset` borra y recrea el esquema vacío previa confirmación manual (`SI`).
   - `python scripts/init_db.py --admin admin` crea o restablece la cuenta administradora solicitando una contraseña de al menos 8 caracteres.
2. **Carga de horarios y catálogos reales (`scripts/cargar_reales.py` y `./cargar_datos_reales.sh`):**
   - El script `scripts/cargar_reales.py` analiza `db/datos_reales/ssa_horarios_2026.txt` y carga únicamente los elementos presentes en la fuente:
     - **Laboratorios (8):** los ambientes cuyo código responde al patrón `P#-Lab#` o `LASIN #` presentes en la fuente, más los laboratorios confirmados `P3-Lab2` y `P3-Lab3` (`LABS_CONFIRMADOS`): `LASIN 1`, `LASIN 2`, `LASIN 3`, `P3-Lab1`, `P3-Lab2`, `P3-Lab3`, `P3-Lab4` y `P4-Lab1`. La capacidad se asigna con `capacidad_de()`: 70 puestos para las salas LASIN y 50 para las demás (dato indicado por la carrera; el encargado puede ajustarlo desde la pantalla de Laboratorios). Sin `--clave-inicial`, cada cuenta docente recibe una contraseña aleatoria (`secrets.token_urlsafe`) que se escribe en `cuentas_docentes.csv` con permisos 600 y está excluido del repositorio.
     - **Docentes (23) y cuentas de usuario:** `separar_nombre()` extrae el título académico (`Lic.`, `Ing.`, `M.Sc.`, `Ph.D.`), los nombres y los dos últimos apellidos según la convención boliviana. Para cada docente crea automáticamente una cuenta con rol `docente` cuyo nombre de usuario se forma con la inicial del primer nombre y el primer apellido sin tildes (por ejemplo `mmorales`; si existe colisión, se agrega la inicial del segundo apellido) y la contraseña inicial `labs2026`.
     - **Materias (20):** todas las asignaturas que figuran en la fuente, con su sigla y nombre.
     - **Horario regular (18 bloques en laboratorio):** exclusivamente las sesiones que se dictan en ambientes de laboratorio (las aulas teóricas se omiten del horario de laboratorios).
     - **Gestiones académicas:** definidas según el calendario académico oficial UMSA 2026 (Res. H.C.U. N.º 500/2025) en `./cargar_datos_reales.sh`:
       - `I/2026`: del `02/02/2026` al `20/06/2026`.
       - `II/2026`: del `03/08/2026` al `18/12/2026` (marcada como gestión activa).
   - **Fidelidad de los datos:** todo atributo ausente en el SSA (`docente.ci`, `docente.categoria`, `materia.semestre`, `laboratorio.nro_equipos` y capacidad real) queda vacío (`NULL`) hasta ser completado por el encargado o el administrador.

---

## 10. Ejecución local y despliegue en la nube (`deploy/`)

### Ejecución local (`./iniciar.sh`)

En desarrollo o demostración local, `./iniciar.sh` inicia el clúster local de PostgreSQL en `.pgdata` (puerto `5433`) si existe y se encuentra detenido, y levanta el servidor WSGI Waitress escuchando en **`http://127.0.0.1:5080`** (configurable mediante la variable de entorno `PUERTO`). El puerto `5060` fue descartado porque navegadores basados en Chromium (Chrome y Microsoft Edge) lo bloquean por política de puertos restringidos.

### Despliegue en Azure for Students (`deploy/azure_crear_vm.sh` y `deploy/instalar_vm.sh`)

La carpeta `deploy/` automatiza el aprovisionamiento y la configuración de la máquina virtual donde corren PostgreSQL y la aplicación. El despliegue vigente está en **Azure for Students**: VM `vm-labs-umsa`, grupo de recursos `rg-labs-umsa`, región `chilecentral` (la más cercana a Bolivia entre las que permite la política de la suscripción), tamaño `Standard_B2ats_v2` (2 vCPU, 1 GB de RAM), Ubuntu 24.04 LTS, disco Premium SSD de 64 GB e IP pública `Standard` estática. Se eligió `Standard_B2ats_v2` porque `Standard_B1s` figura como `NotAvailableForSubscription` en esa región; ambos tamaños forman parte de los servicios gratuitos de la suscripción.

#### 1. Gestión de la VM desde el equipo local (`deploy/azure_crear_vm.sh`)

Usa Azure CLI (`az`) con la sesión iniciada; los valores se pueden sobrescribir con `REGION`, `GRUPO`, `VM` y `TAMANO`.

| Comando | Acción |
| :--- | :--- |
| `./deploy/azure_crear_vm.sh crear` | Crea el grupo de recursos y la VM (`az vm create` con claves SSH, NSG `vm-labs-umsa-nsg`) y abre el puerto `80` en el NSG. |
| `./deploy/azure_crear_vm.sh subir` | Empaqueta el proyecto (excluyendo `.venv`, `.pgdata`, `.env`, `.git`, `__pycache__`, `investigacion` y `cuentas_docentes.csv`), lo copia por `scp` y ejecuta `sudo bash ~/labs-umsa/deploy/instalar_vm.sh` dentro de la VM. |
| `./deploy/azure_crear_vm.sh abrir-postgres` | Consulta la IP pública actual (`https://ifconfig.me`) y crea en el NSG la regla `postgres-mi-ip`, que permite `tcp:5432` solo desde esa IP (`/32`). |
| `./deploy/azure_crear_vm.sh encender` | Inicia la VM. |
| `./deploy/azure_crear_vm.sh apagar` | Desasigna la VM (`az vm deallocate`): deja de consumir cómputo. |
| `./deploy/azure_crear_vm.sh estado` | Muestra nombre, estado e IP pública. |
| `./deploy/azure_crear_vm.sh ssh` | Abre una sesión SSH (`azureuser`). |
| `./deploy/azure_crear_vm.sh borrar` | Elimina el grupo de recursos completo (pide confirmación). |

Como alternativa se conserva `deploy/gcp_crear_vm.sh`, con los mismos subcomandos (sin `borrar`), para una VM `e2-micro` de Google Cloud.

#### 2. Instalación idempotente en la VM (`deploy/instalar_vm.sh`)

Puede ejecutarse repetidas veces para actualizar el código sin perder datos ni credenciales:

- **Sistema y memoria:** configura la zona horaria `America/La_Paz` y crea un archivo *swap* permanente de `1 GB` (`/swapfile` registrado en `/etc/fstab`) para complementar el `1 GB` de RAM de la VM.
- **PostgreSQL ajustado a 1 GB de RAM:** escribe `conf.d/labs-umsa.conf` con `shared_buffers = 128MB`, `work_mem = 4MB`, `maintenance_work_mem = 64MB`, `effective_cache_size = 512MB`, `max_connections = 40`, `timezone = 'America/La_Paz'` y `log_timezone = 'America/La_Paz'`.
- **Acceso a PostgreSQL:** por defecto `listen_addresses = 'localhost'`. Únicamente si se pasa `IP_PERMITIDA`, habilita `listen_addresses = '*'`, agrega la regla `hostssl labs_umsa labs_app <IP_PERMITIDA>/32 scram-sha-256` en `pg_hba.conf` y permite el puerto `5432/tcp` en `ufw` solo desde esa IP.
- **Credenciales y esquema:** si `/opt/labs-umsa/.env` no existe, genera contraseñas aleatorias (`openssl rand`) para el rol `labs_app` y para `SECRET_KEY`, guarda el archivo con permisos `600`, crea la base `labs_umsa` y aplica el esquema de forma idempotente con `scripts/init_db.py`.
- **Aplicación y servicio `systemd`:** sincroniza el código en `/opt/labs-umsa` bajo el usuario de sistema `labsapp`, instala el entorno virtual y configura `/etc/systemd/system/labs-umsa.service` ejecutando `waitress-serve --listen=127.0.0.1:8000 --threads=4 --call app:create_app` con opciones de endurecimiento (`NoNewPrivileges=true`, `ProtectSystem=full`, `PrivateTmp=true`).
- **Proxy inverso `nginx`:** sirve `/static/` directamente (con `expires 7d`) y reenvía las demás peticiones del puerto `80` a `http://127.0.0.1:8000` (`client_max_body_size 2m`).
- **Respaldo diario automático:** crea `/etc/cron.d/labs-umsa-respaldo` para ejecutar a las `03:00` `pg_dump -Fc labs_umsa` hacia `/var/backups/labs-umsa` (propiedad de `postgres`, permisos `700`) y purgar archivos con más de `14 días` de antigüedad.
- **Cortafuegos (`ufw`):** habilita únicamente `OpenSSH`, `80/tcp` y, si se especificó `IP_PERMITIDA`, `5432/tcp` restringido a dicha IP.

#### 3. Consideraciones de costo

Azure for Students otorga 100 USD de crédito sin tarjeta; si el crédito se agotara, los recursos se detienen y no se cobra nada. La VM `Standard_B2ats_v2` (750 h/mes) y el disco P6 de 64 GB están dentro de los servicios gratuitos; la IP pública `Standard` descuenta unos centavos del crédito. Se recomienda apagar la VM con `./deploy/azure_crear_vm.sh apagar` cuando no se use; al ser estática, la IP no cambia al encenderla de nuevo.

---

## 11. Pruebas automatizadas

La suite de pruebas está escrita con `pytest`, cuenta con **71 pruebas** y se ejecuta contra una base de datos PostgreSQL dedicada (`TEST_DATABASE_URL`, por defecto `labs_umsa_test`). En `tests/conftest.py`, la fixture de sesión `base_demo` borra el esquema, reaplica `db/01_schema.sql` y `db/02_logica.sql`, y carga **datos ficticios propios** definidos en `tests/datos_prueba.py` (que nunca se utilizan en producción); además provee la clase auxiliar `Sesion` (que extrae y envía automáticamente el token CSRF) y fixtures autenticadas para los roles `admin`, `encargado` y `docente`.

### Pruebas del motor de base de datos (`tests/test_base_datos.py`)

Verifican que las reglas se cumplan incluso insertando directamente en PostgreSQL sin pasar por Flask:

- Bloqueo de choques de horario en el mismo laboratorio (`ex_horario_lab`) y para un mismo docente con clases distintas (`ex_horario_docente`).
- Permiso de asignar una **misma clase** (`materia + paralelo`) a dos laboratorios simultáneamente, manteniendo el rechazo si el docente intenta dictar una clase distinta en ese horario (`test_misma_clase_puede_ocupar_dos_laboratorios`).
- Permiso de clases contiguas gracias a los rangos semiabiertos `[)`.
- Rechazo de registros de uso que superen la capacidad del laboratorio, que indiquen fechas futuras o que apunten a un laboratorio en mantenimiento.
- Bloqueo del resto del día cuando existe un uso abierto sin `hora_salida` (`ex_uso_lab`), permitiendo usos anteriores a la hora de ingreso.
- Detección de choque entre una reserva y el horario regular, y confirmación de que una reserva rechazada no bloquea la franja.
- Prohibición de solapamiento de fechas entre gestiones y unicidad de una sola gestión activa.
- Verificación de auditoría con `set_config('app.usuario', ...)`: registra cambios de contraseña sin almacenar `password_hash` y no genera filas cuando solo cambia `ultimo_acceso`.
- Sellado automático de `fecha_resolucion` al resolver una incidencia.
- Validación de `fn_cumplimiento` asegurando valores coherentes (`0 <= registradas <= programadas` y `0 <= porcentaje <= 100`).

### Pruebas de la aplicación web (`tests/test_app.py`)

Verifican seguridad, autorización, presentación de horarios y flujos completos extremo a extremo:

- Redirección a `/login` para usuarios sin sesión, rechazo de credenciales inválidas, rechazo HTTP `400` de peticiones `POST` sin token CSRF y bloqueo de redirecciones externas (`?next=//evil.com`).
- Matriz de acceso por rol: acceso total de `admin`, restricción de `encargado` frente a páginas de administración y restricción de `docente` frente a módulos de gestión y administración.
- Aislamiento de datos del docente en `/usos/` (ocultamiento de columna ajena y respuesta `404` al intentar abrir un registro de otro docente) e imposibilidad de registrar un uso a nombre de otro docente manipulando el formulario.
- Descarga válida del reporte en Excel (`/reportes/excel`, verificando cabecera ZIP `PK`).
- Flujo completo de registro de uso eventual y marcado de salida (incluyendo la exigencia de hora explícita cuando el uso abierto corresponde a un día anterior).
- Presentación de mensaje amigable en pantalla ante una violación `ex_horario_lab`.
- Creación de solicitud de reserva en estado `pendiente` por parte de un docente y rechazo HTTP `403` si intenta aprobarla.
- Cambio de contraseña en `/mi-cuenta` y nuevo inicio de sesión con la clave actualizada.
- Acomodación en columnas de clases que coinciden en horario dentro de la grilla (`test_grilla_acomoda_clases_que_se_cruzan`).

---

## 12. Estructura de carpetas

```text
labs-umsa/
├── .env.example                     # Plantilla de variables de entorno (DATABASE_URL, SECRET_KEY, SESSION_COOKIE_SECURE)
├── .gitignore                       # Exclusiones de entorno virtual, caché, .env y datos locales
├── README.md                        # Documentación general del repositorio
├── requirements.txt                 # Dependencias Python fijadas (Flask, psycopg, waitress, openpyxl, pytest, etc.)
├── iniciar.sh                       # Script de arranque local con PostgreSQL (.pgdata) y Waitress en 127.0.0.1:5080
├── cargar_datos_reales.sh           # Atajo para cargar los datos reales del SSA y calendario UMSA 2026
├── app/
│   ├── __init__.py                  # Fábrica create_app(), configuración, CSRF, filtros Jinja2 y manejadores HTTP
│   ├── auth.py                      # Login, logout, /mi-cuenta, carga de usuario y decoradores @login_required / @roles
│   ├── catalogos.py                 # CRUD de laboratorios, docentes, materias, gestiones y usuarios
│   ├── db.py                        # Conexión psycopg 3 por petición, zona America/La_Paz, SAVEPOINT y traducción de errores
│   ├── formularios.py               # Validadores de campos, parseo de argumentos URL y destino_seguro()
│   ├── horarios.py                  # Grilla semanal, acomodación de columnas y mantenimiento del horario regular
│   ├── incidencias.py               # Listado, reporte y actualización de estado de incidencias
│   ├── panel.py                     # Tablero en vivo (gestores) y panel "Mi clase" (docentes)
│   ├── reportes.py                  # Consultas analíticas, exportación a Excel (openpyxl) y visor de auditoría
│   ├── reservas.py                  # Solicitud, listado, aprobación, rechazo y cancelación de reservas
│   ├── usos.py                      # Bitácora, ingreso rápido multi-laboratorio, vinculación de origen y marcado de salida
│   ├── static/
│   │   └── css/
│   │       └── app.css              # Hoja de estilos de la aplicación y estilos de impresión
│   └── templates/
│       ├── base.html                # Plantilla base con barra lateral según rol y mensajes flash
│       ├── _labs.html               # Parcial reutilizable de tarjetas de estado de laboratorios
│       ├── error.html               # Página de errores HTTP 400, 403 y 404
│       ├── error_simple.html        # Contenedor mínimo para errores sin sesión iniciada
│       ├── login.html               # Pantalla de inicio de sesión
│       ├── mi_cuenta.html           # Formulario de cambio de contraseña
│       ├── panel.html               # Panel principal para administradores y encargados
│       ├── panel_docente.html       # Panel principal para docentes
│       ├── catalogos/               # Vistas y formularios de laboratorios, docentes, materias, gestiones y usuarios
│       ├── horarios/                # grilla.html y form.html
│       ├── incidencias/             # lista.html y form.html
│       ├── reportes/                # ver.html y auditoria.html
│       ├── reservas/                # lista.html y form.html
│       └── usos/                    # lista.html, form.html y detalle.html
├── db/
│   ├── 01_schema.sql                # Extensiones, tipo timerange, tablas, CHECK, EXCLUDE e índices
│   ├── 02_logica.sql                # Funciones trigger, auditoría, vistas y fn_cumplimiento()
│   └── datos_reales/
│       └── ssa_horarios_2026.txt    # Horarios reales extraídos del SSA de Informática UMSA
├── deploy/
│   ├── azure_crear_vm.sh            # Aprovisionamiento y operación de la VM en Azure for Students
│   ├── gcp_crear_vm.sh              # Alternativa: VM e2-micro en Google Cloud
│   └── instalar_vm.sh               # Instalación idempotente en Ubuntu 24.04 (PostgreSQL, systemd, nginx, cron, ufw)
├── docs/
│   ├── DOCUMENTACION_TECNICA.md     # Este documento
│   ├── BANCO_DE_PREGUNTAS.md        # Banco de preguntas y consultas SQL
│   └── capturas/                    # Capturas de pantalla (panel.png, horario.png, laboratorios.png)
├── scripts/
│   ├── init_db.py                   # Aplicación idempotente del esquema (--reset) y alta de administrador (--admin)
│   └── cargar_reales.py             # Carga de laboratorios, docentes, materias, usuarios y horarios reales desde el SSA
└── tests/
    ├── conftest.py                  # Fixtures de BD de pruebas, cliente Flask y helper de sesión con CSRF
    ├── datos_prueba.py              # Datos ficticios exclusivos para la suite de pruebas automatizadas
    ├── test_app.py                  # Pruebas funcionales, de roles y de seguridad sobre la aplicación web
    └── test_base_datos.py           # Pruebas directas sobre restricciones, triggers, auditoría y fn_cumplimiento
