# Banco de Preguntas para la Defensa — Sistema de Control de Uso de Laboratorios (Informática UMSA)

---

## A) Requisitos y alcance

### 1. ¿Cuál es el problema concreto que resuelve el sistema y quiénes son sus usuarios?
El sistema reemplaza el control manual de la bitácora de laboratorios de la Carrera de Informática de la UMSA, centralizando el horario regular por gestión, el registro de ingreso y salida, las reservas eventuales, las incidencias de equipos y los reportes de uso. Atiende a tres perfiles definidos en `usuario.rol` (`app/auth.py`): **administrador** (`admin`), **encargado de laboratorio** (`encargado`) y **docente** (`docente`).

### 2. ¿Qué diferencia funcional existe entre los roles `admin`, `encargado` y `docente`?
El `docente` marca ingreso y salida de sus clases, registra usos eventuales (hasta 2 días atrás según `app/usos.py`), solicita o cancela sus propias reservas, reporta incidencias, cambia su contraseña en `/mi-cuenta` y consulta su horario y sus registros. El `encargado` (rol gestor junto con `admin`, verificado en `es_gestor()`) administra catálogos de laboratorios, docentes y materias, define horarios, aprueba/rechaza reservas, atiende incidencias y genera reportes y Excel. Solo el `admin` gestiona `gestion` y `usuario`, elimina registros de catálogos o usos y consulta `/reportes/auditoria`.

### 3. ¿Cómo se clasifican los orígenes de un registro de uso y cómo los identifica el sistema?
En `v_uso_detalle` (`db/02_logica.sql`) todo registro de `registro_uso` se clasifica en tres orígenes: `regular` (si tiene `horario_id`), `reserva` (si tiene `reserva_id`) o `eventual` (si ambos son `NULL`). Cuando un usuario registra un uso desde `/usos/nuevo`, la función `vincular_origen()` en `app/usos.py` busca automáticamente si existe una clase regular o una reserva aprobada del mismo docente y laboratorio en esa franja (con 30 minutos de margen previo) y completa `materia_id` y `paralelo` si quedaron vacíos.

### 4. ¿Cómo funciona el flujo de «ingreso rápido» desde el panel del docente?
En `app/panel.py` (`inicio()`), el sistema consulta las clases del día en `v_horario_detalle` para la gestión activa y calcula el indicador `marcable`: se habilita desde 20 minutos antes de `hora_inicio` hasta `hora_fin`, siempre que aún no exista un `registro_uso` vinculado. Al confirmar en `panel_docente.html`, la ruta `POST /usos/ingreso/<horario_id>` (`ingreso_rapido()` en `app/usos.py`) busca todas las filas de `horario` que correspondan a esa misma clase (misma gestión, docente, materia, paralelo, día y hora de inicio) e inserta el uso con la hora actual de Bolivia y sin `hora_salida` en todos los laboratorios asignados dentro de una sola transacción, dejando la clase en curso hasta que el docente marque la salida.

### 5. ¿Qué ocurre si un docente olvida marcar la salida de un laboratorio y recién lo advierte al día siguiente?
El registro permanece con `hora_salida IS NULL`, lo que el tablero del gestor advierte mediante el contador `olvidados` (`app/panel.py` y `app/templates/panel.html`). Al intentar cerrar la sesión en `POST /usos/<id>/salida` (`app/usos.py`), el sistema detecta que `uso["fecha"] != momento.date()` y rechaza el cierre automático con la hora actual, obligando a ingresar explícitamente la hora real de salida en el formulario.

### 6. ¿Qué reportes ofrece el sistema y en qué formatos pueden exportarse?
El módulo `app/reportes.py` (`datos_reportes()`) presenta cinco análisis filtrables por rango de fechas (`desde` y `hasta`): horas y sesiones por docente (diferenciando regulares y extra), uso y porcentaje de ocupación por laboratorio, materias con más horas (top 15), sesiones por día de la semana y cumplimiento del horario mediante `fn_cumplimiento()`. Además de la vista web imprimible (`reportes/ver.html`), la ruta `/reportes/excel` genera un archivo `.xlsx` en memoria con `openpyxl` que contiene cuatro hojas: *Por docente*, *Por laboratorio*, *Cumplimiento* y *Detalle*.

---

## B) Base de datos y modelado (normalización, claves, relaciones)

### 7. ¿Por qué decidió trabajar con PostgreSQL y SQL explícito vía `psycopg 3` sin un ORM?
Porque las reglas críticas del dominio —evitar solapamientos de horarios, reservas, usos y gestiones— se expresan de forma nativa, atómica y declarativa en PostgreSQL mediante restricciones `EXCLUDE USING gist`, tipos de rango (`timerange`, `daterange`), triggers PL/pgSQL y funciones SQL (`fn_cumplimiento`). Usar SQL explícito con `psycopg 3` (`app/db.py`) evita la sobrecarga de abstracción de un ORM, da control exacto sobre consultas, índices parciales y `SAVEPOINT`, y hace transparente el código frente al motor.

### 8. ¿Qué nivel de normalización cumple el esquema en `db/01_schema.sql`? Justifique con ejemplos.
El esquema cumple Tercera Forma Normal (3FN): cada tabla tiene clave primaria entera (`serial` o `bigserial`), no existen grupos repetitivos ni dependencias parciales ni transitivas. Por ejemplo, `horario`, `reserva` y `registro_uso` referencian por clave foránea a `laboratorio`, `docente` y `materia` en lugar de duplicar nombres, siglas o capacidades; los nombres completos con título (`concat_ws(' ', d.titulo, d.nombres, d.apellidos)`) y las duraciones en minutos se calculan dinámicamente en vistas (`v_uso_detalle`, `v_horario_detalle`, `v_estado_laboratorios`) y no se almacenan como columnas redundantes.

### 9. ¿Por qué `docente` y `usuario` son tablas separadas y no una sola tabla?
Porque responden a conceptos distintos: un `docente` es una entidad académica del catálogo (con `titulo`, `nombres`, `apellidos`, `activo`, y campos opcionales como `ci`, `email`, `telefono` y `categoria`) que puede figurar en horarios históricos sin necesariamente tener cuenta de acceso, mientras que un `usuario` representa una credencial del sistema (`admin`, `encargado` o `docente`). La relación es 1 a 0..1 mediante `usuario.docente_id int UNIQUE REFERENCES docente(id) ON DELETE RESTRICT`, reforzada por el `CHECK (rol <> 'docente' OR docente_id IS NOT NULL)` para garantizar que toda cuenta de docente esté vinculada a su ficha.

### 10. ¿Qué políticas de integridad referencial (`ON DELETE`) eligió y por qué varían entre tablas?
Se aplicó `ON DELETE RESTRICT` en referencias a catálogos maestros (`laboratorio`, `docente`, `materia`) desde `horario`, `reserva`, `registro_uso`, `incidencia` y `usuario`, impidiendo borrar un catálogo con historial asociado. Se usó `ON DELETE CASCADE` únicamente en `horario.gestion_id REFERENCES gestion(id)` porque el horario pertenece al ciclo de vida de una gestión. En cambio, `registro_uso.horario_id`, `registro_uso.reserva_id` e `incidencia.registro_uso_id` usan `ON DELETE SET NULL` para preservar la bitácora y las incidencias históricas aunque se elimine el horario, la reserva o el uso de origen.

### 11. ¿Por qué `registro_uso` almacena `laboratorio_id`, `docente_id`, `materia_id` y `paralelo` si ya tiene `horario_id` y `reserva_id`?
Porque un uso puede ser eventual (sin `horario_id` ni `reserva_id`), y además, si el horario regular se modifica o se elimina posteriormente (`ON DELETE SET NULL`), la bitácora histórica debe conservar fielmente qué laboratorio, docente, materia y paralelo se utilizaron ese día. No constituye una redundancia injustificada, sino la instantánea histórica de un hecho operativo ya ocurrido.

### 12. ¿Cómo garantiza el modelo que un `registro_uso` no pertenezca simultáneamente a un horario regular y a una reserva?
Mediante la restricción `CONSTRAINT ck_uso_origen_unico CHECK (num_nonnulls(horario_id, reserva_id) <= 1)` en `db/01_schema.sql`. La función nativa `num_nonnulls()` de PostgreSQL permite que ambos sean `NULL` (uso eventual) o que solo uno tenga valor (`regular` o `reserva`), pero rechaza cualquier fila que intente llenar ambos campos a la vez.

### 13. ¿Para qué se habilitan las extensiones `btree_gist` y `citext` en `db/01_schema.sql`?
`btree_gist` permite combinar operadores de igualdad o desigualdad escalar (`=`, `<>`) sobre tipos como `int`, `smallint`, `date` o `text` junto con operadores de solapamiento (`&&`) sobre rangos dentro de un mismo índice GiST, requisito indispensable para las restricciones `EXCLUDE`. Por su parte, `citext` (*case-insensitive text*) se emplea en `usuario.username` y `docente.email` para que la unicidad y las búsquedas ignoren diferencias entre mayúsculas y minúsculas sin tener que escribir `lower(...)` en cada consulta.

### 14. ¿Qué garantiza la restricción `CHECK ((estado = 'resuelta') = (fecha_resolucion IS NOT NULL))` en la tabla `incidencia`?
Implementa una bicondicional lógica que asegura coherencia estricta entre estado y marca temporal: si una incidencia está `'resuelta'`, obligatoriamente debe tener `fecha_resolucion`, y si está `'abierta'` o `'en_proceso'`, `fecha_resolucion` debe ser `NULL`. Se complementa con `CHECK (fecha_resolucion IS NULL OR fecha_resolucion >= fecha_reporte)` y con el trigger `tg_incidencia_fecha` (`fn_incidencia_fecha()`), que sella o limpia `fecha_resolucion` automáticamente.

---

## C) Restricciones, triggers, vistas y funciones

### 15. ¿Por qué creó el tipo `timerange` en lugar de usar `tsrange` o comparar `hora_inicio` y `hora_fin` con un trigger?
PostgreSQL ofrece rangos nativos para fechas (`daterange`) y marcas de tiempo (`tsrange`, `tstzrange`), pero no para `TIME`. Definir `CREATE TYPE timerange AS RANGE (subtype = time)` permite usar restricciones `EXCLUDE USING gist` con el operador de solapamiento `&&` directamente sobre horas del día, logrando validación atómica a nivel de índice y resistente a condiciones de carrera entre sesiones concurrentes, algo mucho más difícil y propenso a bloqueos con triggers manuales.

### 16. ¿Por qué las clases contiguas (por ejemplo, 08:00–10:00 y 10:00–12:00) no disparan `ex_horario_lab`?
Porque el constructor `timerange(hora_inicio, hora_fin)` crea por defecto un rango semiabierto `[hora_inicio, hora_fin)`, que incluye el límite inferior y excluye el superior. En consecuencia, `[08:00, 10:00) && [10:00, 12:00)` evalúa a `false`, permitiendo que una clase comience exactamente cuando termina la anterior. En cambio, en `ex_gestion_fechas` se utilizó explícitamente `daterange(fecha_inicio, fecha_fin, '[]')` (cerrado en ambos extremos) porque el último día de una gestión sí pertenece a esa gestión.

### 17. ¿Cómo impide `ex_uso_lab` que se registre un nuevo uso si el laboratorio tiene una sesión abierta sin `hora_salida`?
En PostgreSQL, cuando el límite superior de un rango es `NULL`, `timerange(hora_ingreso, NULL)` se interpreta como el intervalo abierto hacia arriba `[hora_ingreso, ∞)`. Por lo tanto, cualquier intento de registrar otro uso posterior en el mismo laboratorio y fecha solapa con ese rango infinito y dispara `ex_uso_lab` (y análogamente `ex_uso_docente` si el docente intenta abrir otra clase distinta), mientras que un registro previo al `hora_ingreso` sí queda permitido, como se comprueba en `test_uso_abierto_bloquea_el_resto_del_dia` (`tests/test_base_datos.py`).

### 18. ¿Por qué las restricciones `ex_reserva_lab` y `ex_reserva_docente` llevan una cláusula `WHERE`?
Porque solo las reservas vigentes (`estado IN ('pendiente', 'aprobada')`) ocupan el laboratorio o al docente. Al definir restricciones `EXCLUDE` parciales con `WHERE (estado IN ('pendiente', 'aprobada'))`, una reserva `'rechazada'` o `'cancelada'` permanece en la tabla para historial, pero deja libre la franja horaria para nuevas solicitudes, sin necesidad de borrar registros.

### 19. ¿Por qué se necesitaron los triggers `tg_validar_reserva` y `tg_validar_horario_reserva` si ya existen restricciones `EXCLUDE`?
Porque una restricción `EXCLUDE` solo compara filas dentro de una misma tabla y no puede detectar choques entre `reserva` y `horario`. Por ello, `fn_validar_reserva()` impide crear o modificar una reserva vigente que choque con una clase regular (por laboratorio o docente) dentro de la gestión correspondiente, y `fn_validar_horario_reserva()` valida el sentido inverso al asignar o editar un horario que afecte reservas vigentes a partir de `greatest(g.fecha_inicio, current_date)`. Ambos lanzan `ERRCODE = 'exclusion_violation'`.

### 20. ¿Qué validaciones realiza `fn_validar_uso()` y por qué no se implementaron como `CHECK` en `registro_uso`?
`fn_validar_uso()` (en `tg_validar_uso`, `db/02_logica.sql`) verifica cuatro reglas: que el laboratorio esté `'operativo'`, que si `v_lab.capacidad IS NOT NULL` entonces `nro_estudiantes <= v_lab.capacidad` (respetando que `capacidad` es opcional), que `fecha <= current_date` y que el docente esté `activo`. No pueden ser `CHECK` porque tres de ellas consultan columnas de otras tablas (`laboratorio` y `docente`), lo cual SQL no admite en un `CHECK`, y la restricción con `current_date` no es inmutable (una fila válida hoy fallaría en una restauración o revalidación futura).

### 21. ¿Cómo asegura el motor que solo exista una gestión académica activa a la vez?
Mediante el índice único parcial `CREATE UNIQUE INDEX ux_gestion_una_activa ON gestion (activa) WHERE activa` en `db/01_schema.sql`. Como el índice solo indexa las filas con `activa = true`, cualquier intento de tener una segunda gestión con `activa = true` produce `UniqueViolation`. En `app/catalogos.py` (`gestion_activar()`), primero se desactiva la anterior y luego se activa la nueva dentro de la misma transacción HTTP.

### 22. ¿Qué ventaja aportan los índices parciales creados al final de `db/01_schema.sql`?
Índices como `ix_uso_abierto` (`WHERE hora_salida IS NULL`), `ix_incidencia_lab_abierta` (`WHERE estado <> 'resuelta'`) o `ix_uso_horario_fecha` (`WHERE horario_id IS NOT NULL`) indexan únicamente el subconjunto activo y pequeño de filas que consultan el tablero en vivo (`v_estado_laboratorios`), el panel de incidencias y `fn_cumplimiento()`. Esto reduce el tamaño del índice en disco y RAM y acelera tanto las consultas frecuentes como las escrituras sobre registros ya cerrados o resueltos.

### 23. ¿Cómo calcula `fn_cumplimiento(p_desde, p_hasta)` el porcentaje de cumplimiento de cada docente?
La función SQL `STABLE` en `db/02_logica.sql` genera todos los días del intervalo con `generate_series(p_desde, p_hasta, interval '1 day')`, los cruza con `horario` y `gestion` filtrando por `extract(isodow FROM dias.fecha) = h.dia_semana` y excluyendo clases que aún no terminaron (`dias.fecha < current_date OR (dias.fecha = current_date AND h.hora_fin <= localtime)`). Luego hace un `LEFT JOIN LATERAL` con `LIMIT 1` contra `registro_uso` por `(horario_id, fecha)` para evitar duplicar conteos si hubo más de un registro, devuelve el nombre con título (`concat_ws(' ', d.titulo, d.nombres, d.apellidos)`) y calcula `round(100.0 * count(u.id) / nullif(count(*), 0), 1)`.

### 24. ¿Cómo funciona la auditoría genérica con JSONB y cómo evita filtrar contraseñas o generar ruido?
El bloque `DO` en `db/02_logica.sql` instala el trigger `AFTER INSERT OR UPDATE OR DELETE` llamado `tg_auditar` (`fn_auditar()`) en las 9 tablas del sistema. La función serializa `OLD` y `NEW` con `to_jsonb(...) - 'password_hash'`, eliminando siempre el hash de contraseña; lee el usuario responsable desde `current_setting('app.usuario', true)` (fijado por Flask, `init_db` o `carga_ssa` en `scripts/cargar_reales.py`) con respaldo en `session_user`; y en `UPDATE` omite la inserción si solo cambió `ultimo_acceso` y no cambió `password_hash`, evitando llenar `auditoria` en cada inicio de sesión.

---

## D) Backend Flask

### 25. ¿Por qué la aplicación utiliza el patrón *Application Factory* (`create_app`) y ocho blueprints?
`create_app(config=None)` en `app/__init__.py` permite instanciar la aplicación con configuraciones distintas para desarrollo, producción y pruebas (`tests/conftest.py` inyecta `DATABASE_URL` de pruebas y `TESTING=True`) sin estado global compartido. Separar las rutas en ocho blueprints (`auth`, `panel`, `catalogos`, `horarios`, `usos`, `reservas`, `incidencias`, `reportes`) organiza el código por dominio funcional, facilita el mantenimiento y permite asignar prefijos de URL claros (`/horarios`, `/usos`, `/reservas`, `/incidencias`, `/reportes`).

### 26. ¿Cómo se administra el ciclo de vida de la conexión a PostgreSQL por cada petición HTTP?
En `app/db.py`, `get_db()` abre la conexión de forma perezosa la primera vez que la petición consulta la base y la almacena en `flask.g.db` usando `row_factory=dict_row`. Inmediatamente fija `SET TIME ZONE 'America/La_Paz'` y `set_config('app.usuario', ...)` para los triggers de auditoría. Al finalizar la petición, el gancho `app.teardown_appcontext(db.close_db)` ejecuta `commit()` si no hubo excepción no controlada o `rollback()` en caso contrario, y cierra la conexión en un bloque `finally`.

### 27. ¿Por qué `execute()` en `app/db.py` envuelve cada sentencia de escritura en `with db.transaction():`?
En `psycopg 3`, abrir `with db.transaction():` cuando ya hay una transacción activa crea un `SAVEPOINT` (subtransacción). Si un `INSERT`, `UPDATE` o `DELETE` viola una restricción del motor (por ejemplo, `ex_horario_lab`), el `SAVEPOINT` se revierte automáticamente dejando la transacción principal en estado válido. Así Flask puede seguir ejecutando consultas `SELECT` en la misma petición para volver a renderizar el formulario con los catálogos cargados y el mensaje flash de error.

### 28. ¿Cómo traduce el backend los errores técnicos de PostgreSQL a mensajes claros para el usuario?
La función `mensaje_error(e)` en `app/db.py` inspecciona `e.diag.constraint_name` y lo busca en el diccionario `MENSAJES_RESTRICCION` (que cubre las restricciones `ex_*` y `ux_gestion_una_activa`). Si no coincide, clasifica la excepción por tipo: para `UniqueViolation` extrae campo y valor de `e.diag.message_detail` con expresión regular; para `ForeignKeyViolation` avisa que el registro está en uso; y para `CheckViolation`, `ExclusionViolation` o `RaiseException` devuelve `e.diag.message_primary` cuando proviene de un trigger redactado para el usuario, evitando exponer trazas técnicas.

### 29. ¿Por qué existen validaciones tanto en `app/formularios.py` como en PostgreSQL? ¿No es trabajo duplicado?
No es duplicación innecesaria, sino defensa en profundidad con objetivos distintos. `app/formularios.py` (`texto()`, `entero()`, `fecha()`, `hora()`, `opcion()`, `email()`) sanitiza entradas HTTP, controla longitudes y entrega retroalimentación inmediata en el formulario antes de llegar a la base. PostgreSQL, en cambio, garantiza la integridad real incluso ante concurrencia o accesos directos a la base fuera de la web (scripts, `psql` o futuras integraciones).

### 30. ¿Cómo se gestiona la zona horaria entre Python y PostgreSQL para que no existan desfases?
En Python, `app/db.py` define `ZONA = ZoneInfo("America/La_Paz")` y `ahora()` devuelve la fecha y hora local de Bolivia sin depender del reloj UTC del servidor. En la base de datos, `aplicar_esquema()` (`scripts/init_db.py`) ejecuta `ALTER DATABASE ... SET timezone = 'America/La_Paz'`, y tanto cada conexión abierta en `get_db()` (`app/db.py`) como `scripts/cargar_reales.py` refuerzan `SET TIME ZONE 'America/La_Paz'` para que `current_date`, `now()` y `localtime` coincidan siempre con el horario de La Paz.

### 31. ¿Cómo evita el backend que se ejecuten múltiples operaciones en `catalogos.py` dejando dos gestiones activas?
En `gestion_activar()` (`app/catalogos.py`), las dos sentencias (`UPDATE gestion SET activa = false WHERE activa AND id <> %s` y `UPDATE gestion SET activa = true WHERE id = %s`) se ejecutan sobre la misma conexión `g.db` dentro de una única transacción HTTP, que solo se confirma en `close_db()`. Si la segunda sentencia fallara, `close_db()` revertiría toda la transacción; además, `ux_gestion_una_activa` impide en el motor que coexistan dos filas con `activa = true`.

### 32. ¿Qué ventaja tiene usar `row_factory=dict_row` y parámetros con `%s` o `%(nombre)s` en `psycopg 3`?
`dict_row` permite acceder a las columnas por nombre tanto en Python (`uso["hora_salida"]`) como en plantillas Jinja2 (`c.hora_inicio`), haciendo el código independiente del orden posicional de las columnas. Los marcadores `%s` y `%(clave)s` envían los valores separados de la sentencia SQL mediante consultas parametrizadas, lo que además de prevenir inyección SQL permite que `psycopg 3` adapte automáticamente tipos de Python (`date`, `time`, `int`, `None`) a tipos nativos de PostgreSQL.

---

## E) Seguridad

### 33. ¿Cómo se almacenan y verifican las contraseñas de los usuarios?
Las contraseñas nunca se guardan en texto plano: se cifran con `werkzeug.security.generate_password_hash()` (que en Werkzeug 3 utiliza `scrypt` con sal aleatoria por usuario) al crear o editar cuentas (`app/catalogos.py`, `app/auth.py`, `scripts/init_db.py`, `scripts/cargar_reales.py`) y se verifican con `check_password_hash()` en `login()` y `mi_cuenta()`. Además, `fn_auditar()` elimina `password_hash` antes de guardar en `auditoria`, y la vista `reportes.auditoria` vuelve a filtrar esa clave por precaución.

### 34. ¿Cómo está implementada la protección contra CSRF (*Cross-Site Request Forgery*)?
En `app/__init__.py`, un gancho `@app.before_request` (`csrf()`) intercepta todas las peticiones `POST` (salvo si `TESTING_NO_CSRF` está activo) y compara `session.get("csrf")` con el campo oculto `request.form.get("csrf")`; si falta o no coincide, responde `400 Bad Request`. El token se genera por sesión con `secrets.token_urlsafe(32)` mediante `csrf_token()`, expuesto globalmente a las plantillas a través del `context_processor`.

### 35. ¿Cómo se previene la inyección SQL en las consultas y especialmente en la función `eliminar()` de `app/catalogos.py`?
Todas las entradas del usuario viajan exclusivamente como parámetros (`%s` o `%(nombre)s`) a `psycopg 3`, nunca concatenadas en la cadena SQL. En `eliminar(tabla, id_, ok_msg, destino)`, el único identificador interpolado (`f"DELETE FROM {tabla} WHERE id = %s"`) proviene estrictamente de constantes literales internas definidas en las rutas (`"laboratorio"`, `"docente"`, `"materia"`, `"gestion"`), nunca de parámetros HTTP, mientras que `id_` pasa parametrizado y tipado como `<int:id>`.

### 36. ¿Cómo se controla la autorización y cómo se evita que un docente acceda o registre datos de otro docente (IDOR)?
El control de acceso se aplica en cada ruta con `@login_required` y `@roles(...)` (`app/auth.py`), y `cargar_usuario()` verifica en cada petición que el usuario siga `activo` en la tabla `usuario` (si fue desactivado, ejecuta `session.clear()`). Para evitar IDOR, en `app/usos.py` y `app/reservas.py` cuando `g.user["rol"] == "docente"` el backend ignora cualquier `docente_id` enviado por el formulario o la URL y fuerza `g.user["docente_id"]`; además, `puede_tocar(uso)` devuelve `404` si un docente intenta ver o cerrar un uso ajeno, y `atender()` devuelve `403` si intenta aprobar/rechazar o cancelar una reserva que no es suya.

### 37. ¿Qué medidas protegen las cookies de sesión y previenen ataques de *open redirect* y *session fixation*?
En `app/__init__.py` las cookies se configuran con `SESSION_COOKIE_HTTPONLY=True` (inaccesibles desde JavaScript), `SESSION_COOKIE_SAMESITE="Lax"`, expiración de 8 horas (`PERMANENT_SESSION_LIFETIME`) y `SESSION_COOKIE_SECURE` activable por variable de entorno cuando corre detrás de HTTPS. Al autenticar en `login()`, se invoca `session.clear()` antes de asignar `uid` y `username` (mitigando *session fixation*), y las redirecciones con `?next=` o `volver` pasan por `destino_seguro()` (`app/formularios.py`), que solo acepta rutas relativas iniciadas con `/` y rechaza `//` y `\`.

### 38. ¿Por qué el cierre de sesión (`/logout`) y las eliminaciones se realizan mediante `POST` y no `GET`?
Porque las peticiones `GET` deben ser idempotentes y sin efectos secundarios, y además no están protegidas por el token CSRF. Al exigir `methods=["POST"]` para `/logout`, eliminaciones, activación de gestiones, aprobación/rechazo de reservas y cambio de estado de incidencias, se obliga a incluir el token CSRF y se impide que un enlace malicioso o una precarga del navegador altere el estado del sistema.

---

## F) Despliegue en máquina virtual en la nube (Azure for Students)

### 39. ¿Por qué desplegar PostgreSQL dentro de una máquina virtual en la nube en lugar de contratar un servicio administrado (RDS, Cloud SQL, Azure Database)?
En un proyecto académico o institucional con presupuesto acotado, un servicio administrado de PostgreSQL suele multiplicar el costo mensual respecto a una sola VM de Azure for Students (`Standard_B2ats_v2` en `chilecentral`, Ubuntu 24.04 LTS y disco Premium SSD de 64 GB, ambos dentro de los servicios gratuitos de la suscripción, creada con `deploy/azure_crear_vm.sh`). Además, administrar PostgreSQL directamente en la VM otorga control total sobre extensiones (`btree_gist`, `citext`), ajustes de memoria en `conf.d/labs-umsa.conf`, reglas en `pg_hba.conf`, zona horaria y respaldos con `pg_dump`.

### 40. ¿Cómo se expone la aplicación Flask en producción en la VM y qué puertos se abren en el firewall?
No se utiliza el servidor de desarrollo de Flask: `deploy/instalar_vm.sh` configura un servicio `systemd` llamado `labs-umsa` que ejecuta `waitress-serve --listen=127.0.0.1:8000 --threads=4 --call app:create_app` bajo el usuario de sistema `labsapp` (sin shell de inicio y con `NoNewPrivileges=true`, `ProtectSystem=full` y `PrivateTmp=true`). Frente a él, `nginx` actúa como proxy inverso en el puerto `80` (`/etc/nginx/sites-available/labs-umsa`) sirviendo `/static/` directamente. En el grupo de seguridad de red de Azure (`vm-labs-umsa-nsg`) y en `ufw` se abren únicamente los puertos `80/tcp` y `OpenSSH` (`22`); el puerto `8000` nunca sale de `127.0.0.1` y el `5432` permanece cerrado salvo autorización explícita por IP puntual (`IP_PERMITIDA`). Con dominio propio en producción correspondería añadir TLS/HTTPS en el puerto `443`.

### 41. ¿Cómo configuran los scripts `postgresql.conf` y `pg_hba.conf` para asegurar PostgreSQL dentro de la VM?
`deploy/instalar_vm.sh` genera `/etc/postgresql/<ver>/main/conf.d/labs-umsa.conf`, donde `listen_addresses` se mantiene en `'localhost'` por defecto para impedir conexiones desde internet. Solo si se pasa la variable `IP_PERMITIDA`, `listen_addresses` cambia a `'*'` y se añade en `pg_hba.conf` la regla `hostssl labs_umsa labs_app <IP_PERMITIDA>/32 scram-sha-256` (exigiendo cifrado TLS y autenticación `scram-sha-256`, nunca `trust` ni `md5`), junto con la apertura de `5432/tcp` únicamente para esa IP en `ufw` y en GCP. El rol de aplicación `labs_app` no es superusuario y recibe una contraseña aleatoria generada con `openssl rand -hex 16`.

### 42. ¿Qué variables de entorno y precauciones de configuración establece `deploy/instalar_vm.sh` al pasar a la VM?
En la primera ejecución, `deploy/instalar_vm.sh` crea automáticamente `/opt/labs-umsa/.env` con permisos `600` (propiedad de `labsapp`, fuera del control de versiones) conteniendo `DATABASE_URL` con la contraseña aleatoria generada para `labs_app`, una `SECRET_KEY` aleatoria de 64 caracteres hexadecimales (`openssl rand -hex 32`) y `SESSION_COOKIE_SECURE=0` mientras el sitio sirve por HTTP en el puerto `80` (valor que debe cambiarse a `1` al habilitar HTTPS). Por su parte, la configuración de `nginx` reenvía las cabeceras `Host`, `X-Real-IP`, `X-Forwarded-For` y `X-Forwarded-Proto`.

### 43. ¿Cómo está implementada la estrategia de respaldos y cómo se realiza la restauración con `pg_restore` en la VM?
`deploy/instalar_vm.sh` crea el directorio `/var/backups/labs-umsa` (propiedad de `postgres`, modo `700`) y programa en `/etc/cron.d/labs-umsa-respaldo` una tarea diaria a las **03:00** (hora de Bolivia) que ejecuta `pg_dump -Fc labs_umsa > /var/backups/labs-umsa/labs_umsa_$(date +\%F).dump` (formato personalizado comprimido) y rota los archivos eliminando los de más de **14 días** (`find /var/backups/labs-umsa -name '*.dump' -mtime +14 -delete`). Para restaurar, se detiene el servicio (`sudo systemctl stop labs-umsa`), se ejecuta `sudo -u postgres pg_restore -d labs_umsa --clean --if-exists <archivo.dump>` y se reinicia `labs-umsa`; como buena práctica adicional en operación continua, conviene copiar los respaldos fuera de la VM y validar restauraciones periódicas.

### 44. ¿Por qué es crítica la configuración de zona horaria en una VM en la nube y cómo la resuelve el proyecto?
Las VMs en la nube suelen venir en `UTC`, con 4 horas de diferencia respecto a Bolivia (`UTC-4`). Sin ajuste, a partir de las 20:00 de La Paz el servidor consideraría que ya es el día siguiente, alterando `current_date`, `v_estado_laboratorios`, `fn_cumplimiento()`, las validaciones de fechas futuras y la hora de los respaldos. El proyecto lo resuelve en todos los niveles: `deploy/instalar_vm.sh` fija `timedatectl set-timezone America/La_Paz` en Ubuntu 24.04 y configura `timezone = 'America/La_Paz'` y `log_timezone = 'America/La_Paz'` en `labs-umsa.conf`; `scripts/init_db.py` ejecuta `ALTER DATABASE ... SET timezone = 'America/La_Paz'`; `app/db.py` usa `ZoneInfo("America/La_Paz")` y ejecuta `SET TIME ZONE 'America/La_Paz'` en cada conexión.

### 45. ¿Cómo se aplican actualizaciones del código y del esquema en la VM sin perder datos en producción?
Desde la computadora local se ejecuta `./deploy/azure_crear_vm.sh subir`, que empaqueta el repositorio (excluyendo `.venv`, `.pgdata`, `.env`, `.git`, `__pycache__` e `investigacion`), lo transfiere por `scp` y corre `deploy/instalar_vm.sh`. Al ser idempotente, conserva intacto `/opt/labs-umsa/.env` y los datos en PostgreSQL, sincroniza el código en `/opt/labs-umsa` con `rsync --delete`, actualiza dependencias en `.venv`, aplica `scripts/init_db.py` (sin `--reset`, ya que el esquema y las vistas/funciones son idempotentes y ya no existe el flag `--demo`), reinicia `labs-umsa`, recarga `nginx` y verifica `http://127.0.0.1/login`. Ante cambios estructurales destructivos de columnas, primero se tomaría un respaldo con `pg_dump` y se aplicarían migraciones SQL versionadas.

---

## G) Pruebas

### 46. ¿Cómo está estructurada la suite de pruebas automatizadas en `tests/`?
La suite usa `pytest` (71 pruebas en total) y se divide en cuatro archivos: `tests/conftest.py` (fixtures y cliente `Sesion` con manejo automático de sesión y CSRF), `tests/datos_prueba.py` (datos ficticios propios y deterministas exclusivos para pruebas), `tests/test_base_datos.py` (16 pruebas de integridad directamente contra PostgreSQL) y `tests/test_app.py` (pruebas de integración HTTP sobre los blueprints de Flask, roles, flujos, grilla y seguridad). Todas se ejecutan contra la base aislada `labs_umsa_test` configurada vía `TEST_DATABASE_URL`, sin tocar la base principal `labs_umsa` ni los datos reales del SSA.

### 47. ¿Cómo garantiza `tests/conftest.py` que las pruebas sean reproducibles y no dejen basura entre ejecuciones?
La fixture `base_demo` (`scope="session"`, `autouse=True`) recrea completamente `labs_umsa_test` al iniciar la sesión ejecutando `init_db.aplicar_esquema(cx, reset=True)` y `datos_prueba.cargar_demo(cx)` (definida en `tests/datos_prueba.py`, que emplea `random.Random(2026)` para generar catálogos, horarios, usos, reservas, incidencias y cuentas ficticias deterministas como `admin`, `encargado`, `quispe` o `torrez`). Además, las pruebas de base de datos en `test_base_datos.py` envuelven sus mutaciones en `with db.transaction(force_rollback=True):` para revertir automáticamente sus cambios, y las pruebas web que insertan registros los eliminan al concluir.

### 48. ¿Qué verifica `tests/test_base_datos.py` y por qué es importante probar el motor sin pasar por Flask?
Verifica en 16 pruebas que las reglas de negocio se cumplan incluso si alguien inserta datos directamente por SQL: choques en `ex_horario_lab` y `ex_horario_docente`, validez de clases contiguas, permiso para que una misma clase ocupe dos laboratorios a la vez bloqueando en cambio una clase distinta del mismo docente (`test_misma_clase_puede_ocupar_dos_laboratorios`), límite de capacidad, prohibición de fechas futuras, bloqueo del resto del día por uso abierto, laboratorio en mantenimiento, choque de reserva con horario regular, no bloqueo de reservas rechazadas, no solapamiento y unicidad de gestión activa, auditoría sin `password_hash`, silencio de `ultimo_acceso`, sellado automático de `fecha_resolucion` y rango `[0, 100]` de `fn_cumplimiento()`.

### 49. ¿Cómo prueban la protección CSRF y el control de acceso por roles en `tests/test_app.py`?
`test_post_sin_csrf_es_rechazado` envía un `POST /login` directo con `client` sin token y verifica el código `400`; en cambio, la clase auxiliar `Sesion` en `conftest.py` extrae el `<input name="csrf">` del HTML y lo adjunta en las peticiones legítimas. El control de roles se prueba con `@pytest.mark.parametrize` sobre listas de rutas (`PAGINAS_GESTOR`, `PAGINAS_ADMIN`) usando las cuentas ficticias de `labs_umsa_test` (`admin`, `encargado`, `quispe`), verificando que `admin` recibe `200`, `encargado` es redirigido (`302`) en administración, `docente` es redirigido en gestión, y que un docente recibe `404` al consultar un uso ajeno y `403` al intentar aprobar una reserva.

### 50. ¿Cómo se valida en las pruebas que la exportación a Excel, el manejo de choques y la grilla funcionan correctamente?
`test_excel_se_descarga` solicita `GET /reportes/excel` como `encargado`, verifica `status_code == 200` y comprueba que los primeros dos bytes sean `b"PK"` (cabecera ZIP del formato `.xlsx`). `test_choque_muestra_mensaje_amigable` intenta insertar en `/horarios/nuevo` una clase que choca en `LAB-1` y verifica que la respuesta sea `200`, que muestre el mensaje traducido `"ya tiene otra clase"` y que no se guarde ninguna fila. Además, `test_grilla_acomoda_clases_que_se_cruzan` comprueba directamente `acomodar_columnas()` (`app/horarios.py`) con tres clases simultáneas en distintos laboratorios (`LASIN 1`, `LASIN 2`, `P3-Lab4`) y una contigua posterior.

---

## H) Preguntas «trampa» o de mejora

### 51. ¿Qué ocurre en `fn_cumplimiento()` si hay un feriado nacional o un paro universitario en el que no hubo clases?
Es una limitación actual del modelo: `fn_cumplimiento()` genera todos los días del rango con `generate_series` y asume que toda clase del `horario` en esos días debía dictarse, por lo que un feriado reduce artificialmente el porcentaje de cumplimiento. Para mejorarlo, se agregaría una tabla `dia_no_laborable (fecha date PRIMARY KEY, motivo varchar(120))` y se excluirían esas fechas en el CTE `dias` de `fn_cumplimiento()` (y opcionalmente en `panel.py`).

### 52. ¿Qué sucede si alguien inserta una reserva en domingo o en un laboratorio en mantenimiento directamente desde SQL?
A diferencia de `registro_uso` (protegido por `fn_validar_uso()`), en `reserva` la restricción de no reservar los domingos (`fecha.isoweekday() == 7`), de no reservar fechas pasadas y de elegir solo laboratorios operativos y docentes activos se valida actualmente en la capa Flask (`app/reservas.py`), no en el motor. Como mejora, se agregaría un `CHECK (extract(isodow FROM fecha) BETWEEN 1 AND 6)` en `reserva` y se ampliarían las validaciones de estado de laboratorio, docente activo y fecha en `fn_validar_reserva()`.

### 53. ¿Qué pasa si muchos usuarios acceden simultáneamente si `get_db()` abre una conexión nueva en cada petición?
Abrir y cerrar una conexión TCP a PostgreSQL por petición funciona bien para la concurrencia típica de una carrera universitaria (y encaja con los 4 hilos de Waitress y `max_connections = 40` en la VM), pero introduce latencia y podría agotar conexiones bajo picos elevados de tráfico. La mejora directa es incorporar `psycopg_pool.ConnectionPool` (del mismo ecosistema `psycopg 3`) inicializado en `create_app()`, manteniendo la misma interfaz `get_db()`/`close_db()` pero devolviendo conexiones al pool en lugar de cerrarlas.

### 54. ¿Cuáles son las principales debilidades de seguridad actuales si el sistema se publicara directamente en internet?
Se identifican cuatro mejoras prioritarias: (1) habilitar HTTPS con un dominio y certificado TLS (Let's Encrypt) y cambiar `SESSION_COOKIE_SECURE=1` en `/opt/labs-umsa/.env`; (2) `app/__init__.py` define un valor de respaldo para `SECRET_KEY` (`"dev-cambiar-en-produccion"`), por lo que en producción debería fallar al arrancar si falta en el entorno; (3) `/login` carece de *rate limiting* o bloqueo temporal frente a fuerza bruta, mitigable en `nginx` (`limit_req_zone`) y/o en la aplicación; y (4) no existe recuperación de contraseña autoservicio ni rotación del token CSRF por formulario.

### 55. ¿Qué problemas de escalabilidad o mantenimiento aparecerían tras varios años de operación y cómo los resolvería?
Primero, la tabla `auditoria` crecerá indefinidamente; convendría particionarla por rango de `fecha` (anual o semestral) y definir una política de archivado. Segundo, las listas en `usos.py`, `reservas.py`, `incidencias.py` y `reportes.py` usan `LIMIT 300`/`LIMIT 500` sin paginación, lo que debería reemplazarse por paginación por cursor o `LIMIT/OFFSET`. Tercero, `scripts/init_db.py` aplica scripts idempotentes pero no gestiona migraciones evolutivas (`ALTER TABLE`), por lo que en producción continua se incorporaría una tabla `schema_migrations` con scripts incrementales versionados.

---

## I) Consultas SQL en vivo

### 56. Escriba una consulta SQL que muestre los laboratorios actualmente ocupados, indicando código, docente, sigla de la materia, hora de ingreso y minutos transcurridos hasta ahora.
```sql
SELECT codigo,
       docente,
       coalesce(sigla, 'Eventual') AS materia,
       hora_ingreso,
       (extract(epoch FROM localtime - hora_ingreso) / 60)::int AS minutos_transcurridos
  FROM v_estado_laboratorios
 WHERE uso_id IS NOT NULL
 ORDER BY hora_ingreso;
```
Aprovecha la vista `v_estado_laboratorios` (`db/02_logica.sql`), que ya cruza `laboratorio` con el `registro_uso` abierto del día actual (`fecha = current_date AND hora_salida IS NULL`), y calcula el tiempo transcurrido usando `localtime` en la zona horaria `America/La_Paz`.

### 57. Escriba una consulta SQL que obtenga los 5 docentes con mayor cantidad de horas registradas durante la gestión académica activa.
```sql
SELECT concat_ws(' ', d.titulo, d.nombres, d.apellidos) AS docente,
       count(u.id) AS sesiones,
       round(coalesce(sum(u.minutos), 0) / 60.0, 1) AS horas_totales
  FROM docente d
  JOIN v_uso_detalle u ON u.docente_id = d.id
  JOIN gestion g       ON g.activa AND u.fecha BETWEEN g.fecha_inicio AND g.fecha_fin
 WHERE u.hora_salida IS NOT NULL
 GROUP BY d.id, d.titulo, d.apellidos, d.nombres
 ORDER BY horas_totales DESC, sesiones DESC
 LIMIT 5;
```
Usa `v_uso_detalle` para obtener los `minutos` ya calculados, filtra los usos cerrados dentro del rango de fechas de la gestión con `activa = true` y agrupa por docente ordenando de mayor a menor carga horaria.

### 58. Escriba una consulta SQL para listar los laboratorios operativos que están libres en una fecha y franja horaria dadas (por ejemplo, `2026-10-14` de `10:00` a `12:00`), considerando tanto el horario regular como las reservas vigentes.
```sql
SELECT l.id, l.codigo, l.nombre, l.capacidad
  FROM laboratorio l
 WHERE l.estado = 'operativo'
   AND NOT EXISTS (
       SELECT 1
         FROM horario h
         JOIN gestion g ON g.id = h.gestion_id
        WHERE h.laboratorio_id = l.id
          AND DATE '2026-10-14' BETWEEN g.fecha_inicio AND g.fecha_fin
          AND h.dia_semana = extract(isodow FROM DATE '2026-10-14')
          AND timerange(h.hora_inicio, h.hora_fin) && timerange(TIME '10:00', TIME '12:00')
   )
   AND NOT EXISTS (
       SELECT 1
         FROM reserva r
        WHERE r.laboratorio_id = l.id
          AND r.fecha = DATE '2026-10-14'
          AND r.estado IN ('pendiente', 'aprobada')
          AND timerange(r.hora_inicio, r.hora_fin) && timerange(TIME '10:00', TIME '12:00')
   )
 ORDER BY l.codigo;
```
Reutiliza exactamente la misma lógica de solapamiento con `timerange(...) && timerange(...)` y `isodow` que emplean las restricciones `EXCLUDE` y el trigger `fn_validar_reserva()`.

### 59. Escriba una consulta SQL que muestre cuántas incidencias abiertas o en proceso tiene cada laboratorio, desglosadas por prioridad (`alta`, `media`, `baja`), incluyendo los laboratorios sin incidencias pendientes.
```sql
SELECT l.codigo,
       l.nombre,
       count(i.id) FILTER (WHERE i.prioridad = 'alta')  AS alta,
       count(i.id) FILTER (WHERE i.prioridad = 'media') AS media,
       count(i.id) FILTER (WHERE i.prioridad = 'baja')  AS baja,
       count(i.id) AS total_pendientes
  FROM laboratorio l
  LEFT JOIN incidencia i
         ON i.laboratorio_id = l.id
        AND i.estado <> 'resuelta'
 GROUP BY l.id, l.codigo, l.nombre
 ORDER BY alta DESC, total_pendientes DESC, l.codigo;
```
Usa `LEFT JOIN` para no omitir laboratorios sin fallas pendientes, aprovecha el índice parcial `ix_incidencia_lab_abierta` (`WHERE estado <> 'resuelta'`) y utiliza la cláusula estándar `FILTER (WHERE ...)` de PostgreSQL.

### 60. Escriba una consulta SQL sobre la tabla `auditoria` que muestre todas las eliminaciones (`operacion = 'D'`) de registros en `registro_uso` durante los últimos 30 días, extrayendo desde el campo JSONB `antes` la fecha del uso, el tema y el número de estudiantes.
```sql
SELECT a.fecha AS fecha_eliminacion,
       a.usuario AS eliminado_por,
       a.registro_id AS uso_id,
       a.antes ->> 'fecha' AS fecha_uso,
       a.antes ->> 'tema' AS tema,
       (a.antes ->> 'nro_estudiantes')::int AS nro_estudiantes
  FROM auditoria a
 WHERE a.tabla = 'registro_uso'
   AND a.operacion = 'D'
   AND a.fecha >= now() - interval '30 days'
 ORDER BY a.fecha DESC;
```
Demuestra el aprovechamiento de la columna `antes jsonb` alimentada por `fn_auditar()`, utilizando el operador `->>` para extraer atributos del registro eliminado y apoyándose en los índices `ix_auditoria_fecha` y `ix_auditoria_registro`.

---

## J) Origen de los datos reales (SSA), reglas ampliadas y operación concreta

### 61. ¿De dónde provienen los datos reales del sistema, cómo se procesan y qué alcance tiene la fuente del SSA?
Los datos provienen del **Sistema de Seguimiento Académico (SSA)** de la Carrera de Informática UMSA (`ssainformatica.umsa.bo > Inscripciones > Horarios`), extraídos el `2026-12-01` desde la cuenta de un estudiante (Pensum 2023 AJUSTADO) y almacenados en `db/datos_reales/ssa_horarios_2026.txt` en formato de seis campos separados por `|` (`periodo | sigla | materia | paralelo | docente | horario y ambiente`). Su alcance corresponde a las materias habilitadas para ese estudiante, no a toda la oferta de la carrera. El script `scripts/cargar_reales.py` (atajo `./cargar_datos_reales.sh`) filtra los ambientes con la expresión regular `ES_LAB` (`^(P\d+-Lab\d+|LASIN \d+)$`) e incluye los laboratorios confirmados `P3-Lab2` y `P3-Lab3` (`LABS_CONFIRMADOS`), cargando exactamente **8 laboratorios** (`LASIN 1`, `LASIN 2`, `LASIN 3`, `P3-Lab1`, `P3-Lab2`, `P3-Lab3`, `P3-Lab4`, `P4-Lab1`), **23 docentes**, **20 materias**, **18 bloques de horario en laboratorio** y las gestiones `I/2026` (`02/02/2026`–`20/06/2026`) y `II/2026` (`03/08/2026`–`18/12/2026`, activa) según el calendario académico UMSA 2026 (Res. H.C.U. N.º 500/2025).

### 62. ¿Por qué varios campos pasaron a ser opcionales, qué aporta `docente.titulo` y cómo se asigna la capacidad de los laboratorios?
Para respetar estrictamente la integridad de la fuente sin inventar información que el SSA no publica: quedaron como opcionales (`NULL`) `laboratorio.ubicacion`, `laboratorio.capacidad`, `laboratorio.nro_equipos`, `docente.ci`, `docente.categoria` y `materia.semestre`. En paralelo se incorporó el campo `docente.titulo` (`varchar(10)` para `Lic.`, `Ing.`, `M.Sc.`, `Ph.D.`), extraído por `separar_nombre()` en `scripts/cargar_reales.py` y mostrado en vistas y reportes con `concat_ws(' ', d.titulo, d.nombres, d.apellidos)`. En cuanto al aforo, la función `capacidad_de()` de `scripts/cargar_reales.py` asigna 70 puestos a las salas LASIN y 50 a las demás; el encargado puede corregirlo luego desde la pantalla de Laboratorios. Si un laboratorio se crea sin capacidad (`NULL`), `fn_validar_uso()` omite la comprobación de aforo máximo.

### 63. ¿Por qué se eliminó el flag `--demo` de `scripts/init_db.py` y cómo se separan hoy la base real y las pruebas?
Se eliminó `--demo` para impedir que datos ficticios se mezclen o confundan con la operación real en `labs_umsa`. Actualmente `scripts/init_db.py` solo aplica el esquema de forma idempotente (o lo recrea vacío con `--reset`, exigiendo escribir `SI` como confirmación) y crea o restablece una cuenta administradora con `--admin USUARIO` solicitando la contraseña por consola (`getpass`, mínimo 8 caracteres). La carga de producción corre aparte con `scripts/cargar_reales.py` (`./cargar_datos_reales.sh`), mientras que las 71 pruebas automatizadas usan datos ficticios propios en `tests/datos_prueba.py` sobre la base independiente `labs_umsa_test`.

### 64. ¿Cómo se generan las cuentas de los docentes a partir del SSA y qué deben hacer con su contraseña inicial?
Al importar `db/datos_reales/ssa_horarios_2026.txt`, `separar_nombre()` en `scripts/cargar_reales.py` aplica la convención boliviana (las dos últimas palabras como apellidos) y construye el nombre de usuario uniendo la inicial del primer nombre y el primer apellido en minúsculas y sin tildes (`sin_tildes()`, por ejemplo `mmorales` para M.Sc. Menfy Morales Ríos). Si ya existe ese `username` en `usuario`, agrega la inicial del segundo apellido para resolver la colisión. Todas las cuentas docentes se crean con la contraseña inicial `labs2026` (almacenada con `generate_password_hash()`), que cada docente debe cambiar en **Cambiar contraseña** (`/mi-cuenta`, `mi_cuenta()` en `app/auth.py`). Las antiguas cuentas ficticias como `quispe` solo existen en la base de pruebas `labs_umsa_test`.

### 65. ¿Cómo resuelve PostgreSQL la regla de que una misma clase pueda ocupar varios laboratorios a la vez sin permitir choques reales del docente?
En el SSA existe el caso real de `INF-323` paralelo `A` (M.Sc. Menfy Morales Ríos), dictado martes y jueves de `08:00` a `10:00` en `LASIN 1 y LASIN 2`. Para soportarlo en el motor sin relajar el control contra choques reales, las restricciones `ex_horario_docente` y `ex_uso_docente` en `db/01_schema.sql` incluyen una condición de desigualdad `WITH <>` sobre la clave de la clase: `(materia_id::text || '-' || paralelo) WITH <>` en `horario` y `(coalesce(materia_id, 0)::text || '-' || coalesce(paralelo, '')) WITH <>` en `registro_uso`. De este modo, el mismo docente puede tener bloques simultáneos en distintos laboratorios solo si corresponden exactamente a la misma materia y paralelo; cualquier solapamiento con otra materia o paralelo sigue siendo rechazado con `ExclusionViolation`, como valida `test_misma_clase_puede_ocupar_dos_laboratorios`.

### 66. ¿Cómo gestionan el ingreso rápido y la grilla de horarios las clases dictadas en múltiples laboratorios simultáneos?
En `app/usos.py`, `ingreso_rapido(horario_id)` consulta todas las filas de `horario` con la misma `(gestion_id, docente_id, materia_id, paralelo, dia_semana, hora_inicio)` e inserta un `registro_uso` por cada laboratorio dentro de una única transacción `with get_db().transaction():` (si ocurre un error en uno de los ambientes, se revierten todos; `nro_estudiantes` se asigna al laboratorio elegido y `0` a los adicionales para no duplicar el conteo de asistentes). En la vista de horarios (`app/horarios.py`), la función `acomodar_columnas()` agrupa las clases que se superponen en el mismo día y calcula `col` y `ncols` para mostrarlas lado a lado en la grilla sin solaparse visualmente.

### 67. ¿Por qué el script local `./iniciar.sh` utiliza el puerto `5080` en lugar de `5060` y qué operaciones realiza?
El puerto `5060` está reservado para el protocolo SIP y es bloqueado por navegadores basados en Chromium como Google Chrome y Microsoft Edge (`ERR_UNSAFE_PORT`), lo que impedía abrir el sistema localmente. Por esa razón `./iniciar.sh` escucha por defecto en `http://127.0.0.1:5080` (configurable mediante la variable `PUERTO`), inicia automáticamente el clúster local de PostgreSQL en `.pgdata` (puerto `5433`) si existe y se encuentra detenido, abre la URL en el navegador con `xdg-open` y lanza la aplicación con `waitress-serve --listen="127.0.0.1:$PUERTO" --call app:create_app`.

### 68. ¿Qué comandos ofrece `deploy/azure_crear_vm.sh` y cómo se controla el gasto en Azure?
`deploy/azure_crear_vm.sh` crea el grupo de recursos `rg-labs-umsa` y la VM `vm-labs-umsa` en `chilecentral` (tamaño `Standard_B2ats_v2`, Ubuntu 24.04 LTS, disco Premium SSD de 64 GB, IP pública `Standard` estática) y ofrece los subcomandos `crear`, `subir`, `abrir-postgres`, `encender`, `apagar`, `estado`, `ssh` y `borrar`. La suscripción Azure for Students no pide tarjeta: da 100 USD de crédito y, si se agotara, los recursos se detienen sin cobrar nada. El tamaño de la VM y el disco están dentro de los servicios gratuitos; solo la IP estática descuenta centavos del crédito. `apagar` ejecuta `az vm deallocate`, que libera el cómputo (una VM apagada solo desde Linux seguiría facturando), y la IP no cambia al volver a encenderla. Se usó `chilecentral` porque la política de la suscripción solo permite cinco regiones y es la más cercana a Bolivia.

### 69. ¿Qué ajustes específicos aplica `deploy/instalar_vm.sh` para operar de forma estable con 1 GB de RAM en la VM (1 GB)?
Crea un archivo `/swapfile` de **1 GB** (persistido en `/etc/fstab`) para absorber picos de memoria sin que el sistema mate procesos; configura Waitress con `--threads=4` en `127.0.0.1:8000`; y escribe `/etc/postgresql/<ver>/main/conf.d/labs-umsa.conf` con parámetros dimensionados para 1 GB de RAM (`shared_buffers = 128MB`, `work_mem = 4MB`, `maintenance_work_mem = 64MB`, `effective_cache_size = 512MB` y `max_connections = 40`), además de `timezone = 'America/La_Paz'` y `log_timezone = 'America/La_Paz'`.

### 70. ¿Cómo permite el despliegue conectarse desde DBeaver o pgAdmin a PostgreSQL en la VM sin exponer el puerto `5432` a todo internet?
Por defecto `deploy/instalar_vm.sh` mantiene `listen_addresses = 'localhost'` y el puerto `5432` cerrado. Si se requiere acceso puntual (por ejemplo, para inspeccionar la base en vivo durante la defensa), `./deploy/azure_crear_vm.sh abrir-postgres` obtiene la IP pública actual mediante `https://ifconfig.me` y crea la regla `postgres-mi-ip` en el grupo de seguridad de red de Azure, restringida únicamente a `<MI_IP>/32`. Luego, ejecutar `IP_PERMITIDA=<MI_IP> ./deploy/azure_crear_vm.sh subir` cambia `listen_addresses` a `'*'`, agrega `hostssl labs_umsa labs_app <MI_IP>/32 scram-sha-256` en `pg_hba.conf` (exigiendo SSL y contraseña cifrada) y habilita `5432/tcp` en `ufw` solo desde esa IP. Al concluir, volver a ejecutar `./deploy/azure_crear_vm.sh subir` sin `IP_PERMITIDA` restaura `listen_addresses = 'localhost'` y elimina la regla remota de `pg_hba.conf`.
