# Banco de Preguntas para la Defensa — Sistema de Control de Uso de Laboratorios (Informática UMSA)

---

## A) Requisitos y alcance

### 1. ¿Cuál es el problema concreto que resuelve el sistema y quiénes son sus usuarios?
El sistema reemplaza el control manual de la bitácora de laboratorios de la Carrera de Informática de la UMSA, centralizando el horario regular por gestión, el registro de ingreso y salida, las reservas eventuales, las incidencias de equipos y los reportes de uso. Atiende a tres perfiles definidos en `usuario.rol` (`app/auth.py`): **administrador** (`admin`), **encargado de laboratorio** (`encargado`) y **docente** (`docente`).

### 2. ¿Qué diferencia funcional existe entre los roles `admin`, `encargado` y `docente`?
El `docente` marca ingreso y salida de sus clases, registra usos eventuales (hasta 2 días atrás según `app/usos.py`), solicita o cancela sus propias reservas, reporta incidencias y consulta su horario y sus registros. El `encargado` (rol gestor junto con `admin`, verificado en `es_gestor()`) administra catálogos de laboratorios, docentes y materias, define horarios, aprueba/rechaza reservas, atiende incidencias y genera reportes y Excel. Solo el `admin` gestiona `gestion` y `usuario`, elimina registros de catálogos o usos y consulta `/reportes/auditoria`.

### 3. ¿Cómo se clasifican los orígenes de un registro de uso y cómo los identifica el sistema?
En `v_uso_detalle` (`db/02_logica.sql`) todo registro de `registro_uso` se clasifica en tres orígenes: `regular` (si tiene `horario_id`), `reserva` (si tiene `reserva_id`) o `eventual` (si ambos son `NULL`). Cuando un usuario registra un uso desde `/usos/nuevo`, la función `vincular_origen()` en `app/usos.py` busca automáticamente si existe una clase regular o una reserva aprobada del mismo docente y laboratorio en esa franja (con 30 minutos de margen previo) y completa `materia_id` y `paralelo` si quedaron vacíos.

### 4. ¿Cómo funciona el flujo de «ingreso rápido» desde el panel del docente?
En `app/panel.py` (`inicio()`), el sistema consulta las clases del día en `v_horario_detalle` para la gestión activa y calcula el indicador `marcable`: se habilita desde 20 minutos antes de `hora_inicio` hasta `hora_fin`, siempre que aún no exista un `registro_uso` vinculado. Al confirmar en `panel_docente.html`, la ruta `POST /usos/ingreso/<horario_id>` (`ingreso_rapido()` en `app/usos.py`) inserta el uso con la hora actual de Bolivia y sin `hora_salida`, dejando la clase en curso hasta que el docente marque la salida.

### 5. ¿Qué ocurre si un docente olvida marcar la salida de un laboratorio y recién lo advierte al día siguiente?
El registro permanece con `hora_salida IS NULL`, lo que el tablero del gestor advierte mediante el contador `olvidados` (`app/panel.py` y `app/templates/panel.html`). Al intentar cerrar la sesión en `POST /usos/<id>/salida` (`app/usos.py`), el sistema detecta que `uso["fecha"] != momento.date()` y rechaza el cierre automático con la hora actual, obligando a ingresar explícitamente la hora real de salida en el formulario.

### 6. ¿Qué reportes ofrece el sistema y en qué formatos pueden exportarse?
El módulo `app/reportes.py` (`datos_reportes()`) presenta cinco análisis filtrables por rango de fechas (`desde` y `hasta`): horas y sesiones por docente (diferenciando regulares y extra), uso y porcentaje de ocupación por laboratorio, materias con más horas (top 15), sesiones por día de la semana y cumplimiento del horario mediante `fn_cumplimiento()`. Además de la vista web imprimible (`reportes/ver.html`), la ruta `/reportes/excel` genera un archivo `.xlsx` en memoria con `openpyxl` que contiene cuatro hojas: *Por docente*, *Por laboratorio*, *Cumplimiento* y *Detalle*.

---

## B) Base de datos y modelado (normalización, claves, relaciones)

### 7. ¿Por qué decidió trabajar con PostgreSQL y SQL explícito vía `psycopg 3` sin un ORM?
Porque las reglas críticas del dominio —evitar solapamientos de horarios, reservas, usos y gestiones— se expresan de forma nativa, atómica y declarativa en PostgreSQL mediante restricciones `EXCLUDE USING gist`, tipos de rango (`timerange`, `daterange`), triggers PL/pgSQL y funciones SQL (`fn_cumplimiento`). Usar SQL explícito con `psycopg 3` (`app/db.py`) evita la sobrecarga de abstracción de un ORM, da control exacto sobre consultas, índices parciales y `SAVEPOINT`, y hace transparente el código frente al motor.

### 8. ¿Qué nivel de normalización cumple el esquema en `db/01_schema.sql`? Justifique con ejemplos.
El esquema cumple Tercera Forma Normal (3FN): cada tabla tiene clave primaria entera (`serial` o `bigserial`), no existen grupos repetitivos ni dependencias parciales ni transitivas. Por ejemplo, `horario`, `reserva` y `registro_uso` referencian por clave foránea a `laboratorio`, `docente` y `materia` en lugar de duplicar nombres, siglas o capacidades; los nombres completos y duraciones se calculan dinámicamente en vistas (`v_uso_detalle`, `v_horario_detalle`) y no se almacenan como columnas redundantes.

### 9. ¿Por qué `docente` y `usuario` son tablas separadas y no una sola tabla?
Porque responden a conceptos distintos: un `docente` es una entidad académica del catálogo (con `ci`, `categoria`, `activo`) que puede figurar en horarios históricos sin necesariamente tener cuenta de acceso, mientras que un `usuario` representa una credencial del sistema (`admin`, `encargado` o `docente`). La relación es 1 a 0..1 mediante `usuario.docente_id int UNIQUE REFERENCES docente(id) ON DELETE RESTRICT`, reforzada por el `CHECK (rol <> 'docente' OR docente_id IS NOT NULL)` para garantizar que toda cuenta de docente esté vinculada a su ficha.

### 10. ¿Qué políticas de integridad referencial (`ON DELETE`) eligió y por qué varían entre tablas?
Se aplicó `ON DELETE RESTRICT` en referencias a catálogos maestros (`laboratorio`, `docente`, `materia`) desde `horario`, `reserva`, `registro_uso`, `incidencia` y `usuario`, impidiendo borrar un catálogo con historial asociado. Se usó `ON DELETE CASCADE` únicamente en `horario.gestion_id REFERENCES gestion(id)` porque el horario pertenece al ciclo de vida de una gestión. En cambio, `registro_uso.horario_id`, `registro_uso.reserva_id` e `incidencia.registro_uso_id` usan `ON DELETE SET NULL` para preservar la bitácora y las incidencias históricas aunque se elimine el horario, la reserva o el uso de origen.

### 11. ¿Por qué `registro_uso` almacena `laboratorio_id`, `docente_id`, `materia_id` y `paralelo` si ya tiene `horario_id` y `reserva_id`?
Porque un uso puede ser eventual (sin `horario_id` ni `reserva_id`), y además, si el horario regular se modifica o se elimina posteriormente (`ON DELETE SET NULL`), la bitácora histórica debe conservar fielmente qué laboratorio, docente, materia y paralelo se utilizaron ese día. No constituye una redundancia injustificada, sino la instantánea histórica de un hecho operativo ya ocurrido.

### 12. ¿Cómo garantiza el modelo que un `registro_uso` no pertenezca simultáneamente a un horario regular y a una reserva?
Mediante la restricción `CONSTRAINT ck_uso_origen_unico CHECK (num_nonnulls(horario_id, reserva_id) <= 1)` en `db/01_schema.sql`. La función nativa `num_nonnulls()` de PostgreSQL permite que ambos sean `NULL` (uso eventual) o que solo uno tenga valor (`regular` o `reserva`), pero rechaza cualquier fila que intente llenar ambos campos a la vez.

### 13. ¿Para qué se habilitan las extensiones `btree_gist` y `citext` en `db/01_schema.sql`?
`btree_gist` permite combinar operadores de igualdad escalar (`=`) sobre tipos como `int`, `smallint` o `date` junto con operadores de solapamiento (`&&`) sobre rangos dentro de un mismo índice GiST, requisito indispensable para las restricciones `EXCLUDE`. Por su parte, `citext` (*case-insensitive text*) se emplea en `usuario.username` y `docente.email` para que la unicidad y las búsquedas ignoren diferencias entre mayúsculas y minúsculas sin tener que escribir `lower(...)` en cada consulta.

### 14. ¿Qué garantiza la restricción `CHECK ((estado = 'resuelta') = (fecha_resolucion IS NOT NULL))` en la tabla `incidencia`?
Implementa una bicondicional lógica que asegura coherencia estricta entre estado y marca temporal: si una incidencia está `'resuelta'`, obligatoriamente debe tener `fecha_resolucion`, y si está `'abierta'` o `'en_proceso'`, `fecha_resolucion` debe ser `NULL`. Se complementa con `CHECK (fecha_resolucion IS NULL OR fecha_resolucion >= fecha_reporte)` y con el trigger `tg_incidencia_fecha` (`fn_incidencia_fecha()`), que sella o limpia `fecha_resolucion` automáticamente.

---

## C) Restricciones, triggers, vistas y funciones

### 15. ¿Por qué creó el tipo `timerange` en lugar de usar `tsrange` o comparar `hora_inicio` y `hora_fin` con un trigger?
PostgreSQL ofrece rangos nativos para fechas (`daterange`) y marcas de tiempo (`tsrange`, `tstzrange`), pero no para `TIME`. Definir `CREATE TYPE timerange AS RANGE (subtype = time)` permite usar restricciones `EXCLUDE USING gist` con el operador de solapamiento `&&` directamente sobre horas del día, logrando validación atómica a nivel de índice y resistente a condiciones de carrera entre sesiones concurrentes, algo mucho más difícil y propenso a bloqueos con triggers manuales.

### 16. ¿Por qué las clases contiguas (por ejemplo, 08:00–10:00 y 10:00–12:00) no disparan `ex_horario_lab`?
Porque el constructor `timerange(hora_inicio, hora_fin)` crea por defecto un rango semiabierto `[hora_inicio, hora_fin)`, que incluye el límite inferior y excluye el superior. En consecuencia, `[08:00, 10:00) && [10:00, 12:00)` evalúa a `false`, permitiendo que una clase comience exactamente cuando termina la anterior. En cambio, en `ex_gestion_fechas` se utilizó explícitamente `daterange(fecha_inicio, fecha_fin, '[]')` (cerrado en ambos extremos) porque el último día de una gestión sí pertenece a esa gestión.

### 17. ¿Cómo impide `ex_uso_lab` que se registre un nuevo uso si el laboratorio tiene una sesión abierta sin `hora_salida`?
En PostgreSQL, cuando el límite superior de un rango es `NULL`, `timerange(hora_ingreso, NULL)` se interpreta como el intervalo abierto hacia arriba `[hora_ingreso, ∞)`. Por lo tanto, cualquier intento de registrar otro uso posterior en el mismo laboratorio y fecha solapa con ese rango infinito y dispara `ex_uso_lab` (y análogamente `ex_uso_docente`), mientras que un registro previo al `hora_ingreso` sí queda permitido, como se comprueba en `test_uso_abierto_bloquea_el_resto_del_dia` (`tests/test_base_datos.py`).

### 18. ¿Por qué las restricciones `ex_reserva_lab` y `ex_reserva_docente` llevan una cláusula `WHERE`?
Porque solo las reservas vigentes (`estado IN ('pendiente', 'aprobada')`) ocupan el laboratorio o al docente. Al definir restricciones `EXCLUDE` parciales con `WHERE (estado IN ('pendiente', 'aprobada'))`, una reserva `'rechazada'` o `'cancelada'` permanece en la tabla para historial, pero deja libre la franja horaria para nuevas solicitudes, sin necesidad de borrar registros.

### 19. ¿Por qué se necesitaron los triggers `tg_validar_reserva` y `tg_validar_horario_reserva` si ya existen restricciones `EXCLUDE`?
Porque una restricción `EXCLUDE` solo compara filas dentro de una misma tabla y no puede detectar choques entre `reserva` y `horario`. Por ello, `fn_validar_reserva()` impide crear o modificar una reserva vigente que choque con una clase regular (por laboratorio o docente) dentro de la gestión correspondiente, y `fn_validar_horario_reserva()` valida el sentido inverso al asignar o editar un horario que afecte reservas vigentes a partir de `greatest(g.fecha_inicio, current_date)`. Ambos lanzan `ERRCODE = 'exclusion_violation'`.

### 20. ¿Qué validaciones realiza `fn_validar_uso()` y por qué no se implementaron como `CHECK` en `registro_uso`?
`fn_validar_uso()` (en `tg_validar_uso`, `db/02_logica.sql`) verifica cuatro reglas: que el laboratorio esté `'operativo'`, que `nro_estudiantes <= v_lab.capacidad`, que `fecha <= current_date` y que el docente esté `activo`. No pueden ser `CHECK` porque las tres primeras consultan columnas de otras tablas (`laboratorio` y `docente`), lo cual SQL no admite en un `CHECK`, y la restricción con `current_date` no es inmutable (una fila válida hoy fallaría en una restauración o revalidación futura).

### 21. ¿Cómo asegura el motor que solo exista una gestión académica activa a la vez?
Mediante el índice único parcial `CREATE UNIQUE INDEX ux_gestion_una_activa ON gestion (activa) WHERE activa` en `db/01_schema.sql`. Como el índice solo indexa las filas con `activa = true`, cualquier intento de tener una segunda gestión con `activa = true` produce `UniqueViolation`. En `app/catalogos.py` (`gestion_activar()`), primero se desactiva la anterior y luego se activa la nueva dentro de la misma transacción HTTP.

### 22. ¿Qué ventaja aportan los índices parciales creados al final de `db/01_schema.sql`?
Índices como `ix_uso_abierto` (`WHERE hora_salida IS NULL`), `ix_incidencia_lab_abierta` (`WHERE estado <> 'resuelta'`) o `ix_uso_horario_fecha` (`WHERE horario_id IS NOT NULL`) indexan únicamente el subconjunto activo y pequeño de filas que consultan el tablero en vivo (`v_estado_laboratorios`), el panel de incidencias y `fn_cumplimiento()`. Esto reduce el tamaño del índice en disco y RAM y acelera tanto las consultas frecuentes como las escrituras sobre registros ya cerrados o resueltos.

### 23. ¿Cómo calcula `fn_cumplimiento(p_desde, p_hasta)` el porcentaje de cumplimiento de cada docente?
La función SQL `STABLE` en `db/02_logica.sql` genera todos los días del intervalo con `generate_series(p_desde, p_hasta, interval '1 day')`, los cruza con `horario` y `gestion` filtrando por `extract(isodow FROM dias.fecha) = h.dia_semana` y excluyendo clases que aún no terminaron (`dias.fecha < current_date OR (dias.fecha = current_date AND h.hora_fin <= localtime)`). Luego hace un `LEFT JOIN LATERAL` con `LIMIT 1` contra `registro_uso` por `(horario_id, fecha)` para evitar duplicar conteos si hubo más de un registro, y calcula `round(100.0 * count(u.id) / nullif(count(*), 0), 1)`.

### 24. ¿Cómo funciona la auditoría genérica con JSONB y cómo evita filtrar contraseñas o generar ruido?
El bloque `DO` en `db/02_logica.sql` instala el trigger `AFTER INSERT OR UPDATE OR DELETE` llamado `tg_auditar` (`fn_auditar()`) en las 9 tablas del sistema. La función serializa `OLD` y `NEW` con `to_jsonb(...) - 'password_hash'`, eliminando siempre el hash de contraseña; lee el usuario responsable desde `current_setting('app.usuario', true)` (fijado por Flask o `init_db`) con respaldo en `session_user`; y en `UPDATE` omite la inserción si solo cambió `ultimo_acceso` y no cambió `password_hash`, evitando llenar `auditoria` en cada inicio de sesión.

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
Tanto `app/db.py` como `scripts/init_db.py` definen `ZONA = ZoneInfo("America/La_Paz")`, y la función `ahora()` devuelve la fecha y hora local de Bolivia sin depender del reloj UTC del servidor. En la base de datos, `aplicar_esquema()` ejecuta `ALTER DATABASE ... SET timezone = 'America/La_Paz'`, y cada conexión abierta en `get_db()` refuerza `SET TIME ZONE 'America/La_Paz'` para que `current_date`, `now()` y `localtime` coincidan siempre con el horario de La Paz.

### 31. ¿Cómo evita el backend que se ejecuten múltiples operaciones en `catalogos.py` dejando dos gestiones activas?
En `gestion_activar()` (`app/catalogos.py`), las dos sentencias (`UPDATE gestion SET activa = false WHERE activa AND id <> %s` y `UPDATE gestion SET activa = true WHERE id = %s`) se ejecutan sobre la misma conexión `g.db` dentro de una única transacción HTTP, que solo se confirma en `close_db()`. Si la segunda sentencia fallara, `close_db()` revertiría toda la transacción; además, `ux_gestion_una_activa` impide en el motor que coexistan dos filas con `activa = true`.

### 32. ¿Qué ventaja tiene usar `row_factory=dict_row` y parámetros con `%s` o `%(nombre)s` en `psycopg 3`?
`dict_row` permite acceder a las columnas por nombre tanto en Python (`uso["hora_salida"]`) como en plantillas Jinja2 (`c.hora_inicio`), haciendo el código independiente del orden posicional de las columnas. Los marcadores `%s` y `%(clave)s` envían los valores separados de la sentencia SQL mediante consultas parametrizadas, lo que además de prevenir inyección SQL permite que `psycopg 3` adapte automáticamente tipos de Python (`date`, `time`, `int`, `None`) a tipos nativos de PostgreSQL.

---

## E) Seguridad

### 33. ¿Cómo se almacenan y verifican las contraseñas de los usuarios?
Las contraseñas nunca se guardan en texto plano: se cifran con `werkzeug.security.generate_password_hash()` (que en Werkzeug 3 utiliza `scrypt` con sal aleatoria por usuario) al crear o editar cuentas (`app/catalogos.py`, `app/auth.py`, `scripts/init_db.py`) y se verifican con `check_password_hash()` en `login()` y `mi_cuenta()`. Además, `fn_auditar()` elimina `password_hash` antes de guardar en `auditoria`, y la vista `reportes.auditoria` vuelve a filtrar esa clave por precaución.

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

## F) Despliegue en máquina virtual en la nube

### 39. ¿Por qué desplegar PostgreSQL dentro de una máquina virtual en la nube en lugar de contratar un servicio administrado (RDS, Cloud SQL, Azure Database)?
En un proyecto académico o institucional con presupuesto acotado, un servicio administrado de PostgreSQL suele multiplicar el costo mensual respecto a una sola VM pequeña donde conviven la aplicación Flask y PostgreSQL. Además, administrar PostgreSQL directamente en la VM otorga control total sobre extensiones (`btree_gist`, `citext`), configuración de `postgresql.conf` y `pg_hba.conf`, zona horaria, respaldos con `pg_dump` y aprendizaje práctico de administración de servidores Linux y bases de datos.

### 40. ¿Cómo debe exponerse la aplicación Flask en producción en la VM y qué puertos deben abrirse en el firewall?
No debe usarse el servidor de desarrollo de Flask; el proyecto incluye `waitress` en `requirements.txt` (o en Linux también suele usarse Gunicorn) escuchando en `127.0.0.1` (por ejemplo, puerto `8000`) como servicio `systemd`, detrás de un proxy inverso como Nginx o Caddy con TLS (Let's Encrypt). En el firewall de la nube y en `ufw` solo deben abrirse los puertos públicos `80` (redirección a HTTPS), `443` (HTTPS) y `22` (SSH, preferiblemente restringido por IP y solo con clave SSH); **nunca** debe abrirse al exterior el puerto `5432` de PostgreSQL ni el puerto interno de Waitress.

### 41. ¿Cómo debe configurarse `postgresql.conf` y `pg_hba.conf` para asegurar PostgreSQL dentro de la VM?
En `postgresql.conf`, `listen_addresses` debe mantenerse en `'localhost'` (salvo que exista una red privada dedicada) para impedir conexiones desde internet. En `pg_hba.conf`, las conexiones locales TCP (`127.0.0.1/32` y `::1/128`) para el usuario de aplicación (`labs_app`) deben restringirse únicamente a la base `labs_umsa` utilizando autenticación `scram-sha-256` (evitando `trust` o `md5`), y el usuario de la aplicación no debe ser superusuario (`NOSUPERUSER`), reservando `postgres` solo para administración local.

### 42. ¿Qué variables de entorno y precauciones de configuración requiere la aplicación al pasar a la VM?
En el archivo `.env` de producción (con permisos `600` y fuera del control de versiones) deben definirse: una `SECRET_KEY` aleatoria larga (nunca el valor por defecto de desarrollo), la `DATABASE_URL` con una contraseña robusta para `labs_app`, y `SESSION_COOKIE_SECURE=1` para que la cookie de sesión viaje exclusivamente sobre HTTPS. Si la app corre detrás de Nginx, conviene configurar correctamente las cabeceras `X-Forwarded-For` y `X-Forwarded-Proto` (y `ProxyFix` si se requiere conocer la IP/esquema real).

### 43. ¿Cómo implementaría una estrategia de respaldos y pruebas de restauración con `pg_dump` en la VM?
Se programaría un trabajo diario en `cron` o un *timer* de `systemd` fuera del horario de clases (por ejemplo, 02:00 hora de Bolivia) ejecutando `pg_dump -Fc -U labs_app -h localhost labs_umsa -f /var/backups/labs_umsa_$(date +%F).dump` (formato personalizado comprimido). Los respaldos deben rotarse (por ejemplo, conservar los últimos 14 o 30 días), copiarse fuera de la VM (almacenamiento de objetos o servidor externo) para sobrevivir a fallas de disco, y validarse periódicamente restaurando un respaldo en una base de prueba con `pg_restore`.

### 44. ¿Por qué es crítica la configuración de zona horaria en una VM en la nube y cómo la resuelve el proyecto?
Las VMs en la nube vienen configuradas por defecto en `UTC`, que tiene 4 horas de diferencia respecto a Bolivia (`UTC-4`). Sin ajuste, a partir de las 20:00 de La Paz el servidor consideraría que ya es el día siguiente, rompiendo `current_date`, el tablero del día (`v_estado_laboratorios`), `fn_cumplimiento()` y la validación de fechas futuras. El proyecto lo mitiga en tres niveles: `ZoneInfo("America/La_Paz")` en Python (`app/db.py`), `ALTER DATABASE ... SET timezone = 'America/La_Paz'` en `scripts/init_db.py` y `SET TIME ZONE 'America/La_Paz'` en cada conexión, aunque además conviene fijar `timedatectl set-timezone America/La_Paz` en la VM para alinear logs y `cron`.

### 45. ¿Cómo aplicaría actualizaciones del sistema y del esquema sin perder datos en producción?
Antes de desplegar cambios, se realiza un respaldo previo con `pg_dump`, se detiene o recarga ordenadamente el servicio `systemd` tras actualizar el código y dependencias del entorno virtual, y se aplica únicamente `python scripts/init_db.py` (sin `--reset` ni `--demo`, ya que el esquema y las vistas/funciones son idempotentes con `IF NOT EXISTS` y `CREATE OR REPLACE`). Si hubiera cambios estructurales destructivos o alteraciones de columnas, se ejecutarían scripts SQL de migración versionados y probados previamente en una copia de la base.

---

## G) Pruebas

### 46. ¿Cómo está estructurada la suite de pruebas automatizadas en `tests/`?
La suite usa `pytest` y se divide en tres archivos: `tests/conftest.py` (fixtures y cliente con manejo de sesión y CSRF), `tests/test_base_datos.py` (15 pruebas de integridad directamente contra PostgreSQL) y `tests/test_app.py` (pruebas de integración HTTP sobre los blueprints de Flask, roles, flujos y seguridad). Todas corren contra una base dedicada (`labs_umsa_test`) configurada vía `TEST_DATABASE_URL`, evitando tocar la base de desarrollo.

### 47. ¿Cómo garantiza `tests/conftest.py` que las pruebas sean reproducibles y no dejen basura entre ejecuciones?
La fixture `base_demo` (`scope="session"`, `autouse=True`) recrea completamente la base de pruebas al iniciar la sesión ejecutando `init_db.aplicar_esquema(cx, reset=True)` y `init_db.cargar_demo(cx)` (que usa `random.Random(2026)` para generar datos deterministas). Además, las pruebas de base de datos en `test_base_datos.py` envuelven sus mutaciones en `with db.transaction(force_rollback=True):`, revirtiendo automáticamente los cambios al salir del bloque, y las pruebas web que insertan registros los eliminan al concluir.

### 48. ¿Qué verifica `tests/test_base_datos.py` y por qué es importante probar el motor sin pasar por Flask?
Verifica que las reglas de negocio se cumplan incluso si alguien inserta datos directamente por SQL: choques en `ex_horario_lab` y `ex_horario_docente`, validez de clases contiguas, límite de capacidad, prohibición de fechas futuras, bloqueo del resto del día por uso abierto, laboratorio en mantenimiento, choque de reserva con horario regular, no bloqueo de reservas rechazadas, no solapamiento y unicidad de gestión activa, auditoría sin `password_hash`, silencio de `ultimo_acceso`, sellado automático de `fecha_resolucion` y rango `[0, 100]` de `fn_cumplimiento()`.

### 49. ¿Cómo prueban la protección CSRF y el control de acceso por roles en `tests/test_app.py`?
`test_post_sin_csrf_es_rechazado` envía un `POST /login` directo con `client` sin token y verifica el código `400`; en cambio, la clase auxiliar `Sesion` en `conftest.py` extrae el `<input name="csrf">` del HTML y lo adjunta en las peticiones legítimas. El control de roles se prueba con `@pytest.mark.parametrize` sobre listas de rutas (`PAGINAS_GESTOR`, `PAGINAS_ADMIN`) verificando que `admin` recibe `200`, `encargado` es redirigido (`302`) en administración, `docente` es redirigido en gestión, y que un docente recibe `404` al consultar un uso ajeno y `403` al intentar aprobar una reserva.

### 50. ¿Cómo se valida en las pruebas que la exportación a Excel y el manejo de choques en la interfaz funcionan correctamente?
`test_excel_se_descarga` solicita `GET /reportes/excel` como `encargado`, verifica `status_code == 200` y comprueba que los primeros dos bytes sean `b"PK"` (cabecera de archivo ZIP propia del formato `.xlsx`). Por su parte, `test_choque_muestra_mensaje_amigable` intenta insertar en `/horarios/nuevo` una clase que choca en `LAB-1` y verifica que la respuesta sea `200` (vuelve al formulario), que contenga el mensaje traducido `"ya tiene otra clase"` y que no se haya guardado ninguna fila en `horario`.

---

## H) Preguntas «trampa» o de mejora

### 51. ¿Qué ocurre en `fn_cumplimiento()` si hay un feriado nacional o un paro universitario en el que no hubo clases?
Es una limitación actual del modelo: `fn_cumplimiento()` genera todos los días del rango con `generate_series` y asume que toda clase del `horario` en esos días debía dictarse, por lo que un feriado reduce artificialmente el porcentaje de cumplimiento. Para mejorarlo, se agregaría una tabla `dia_no_laborable (fecha date PRIMARY KEY, motivo varchar(120))` y se excluirían esas fechas en el CTE `dias` de `fn_cumplimiento()` (y opcionalmente en `panel.py`).

### 52. ¿Qué sucede si alguien inserta una reserva en domingo o en un laboratorio en mantenimiento directamente desde SQL?
A diferencia de `registro_uso` (protegido por `fn_validar_uso()`), en `reserva` la restricción de no reservar los domingos (`fecha.isoweekday() == 7`), de no reservar fechas pasadas y de elegir solo laboratorios operativos y docentes activos se valida actualmente en la capa Flask (`app/reservas.py`), no en el motor. Como mejora, se agregaría un `CHECK (extract(isodow FROM fecha) BETWEEN 1 AND 6)` en `reserva` y se ampliarían las validaciones de estado de laboratorio, docente activo y fecha en `fn_validar_reserva()`.

### 53. ¿Qué pasa si muchos usuarios acceden simultáneamente si `get_db()` abre una conexión nueva en cada petición?
Abrir y cerrar una conexión TCP a PostgreSQL por petición funciona bien para la concurrencia típica de una carrera universitaria, pero introduce latencia y puede agotar `max_connections` bajo picos de tráfico. La mejora directa es incorporar `psycopg_pool.ConnectionPool` (del mismo ecosistema `psycopg 3`) inicializado en `create_app()`, manteniendo la misma interfaz `get_db()`/`close_db()` pero devolviendo conexiones al pool en lugar de cerrarlas.

### 54. ¿Cuáles son las principales debilidades de seguridad actuales si el sistema se publicara directamente en internet?
Se identifican tres mejoras prioritarias: (1) `app/__init__.py` define un valor de respaldo para `SECRET_KEY` (`"dev-cambiar-en-produccion"`), por lo que en producción debería fallar al arrancar si no está configurada por entorno; (2) `/login` carece de *rate limiting* o bloqueo temporal frente a fuerza bruta, lo cual debería mitigarse en Nginx (`limit_req_zone`) y/o en la aplicación; y (3) no existe recuperación de contraseña autoservicio ni rotación del token CSRF por formulario.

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
SELECT d.apellidos || ', ' || d.nombres AS docente,
       count(u.id) AS sesiones,
       round(coalesce(sum(u.minutos), 0) / 60.0, 1) AS horas_totales
  FROM docente d
  JOIN v_uso_detalle u ON u.docente_id = d.id
  JOIN gestion g       ON g.activa AND u.fecha BETWEEN g.fecha_inicio AND g.fecha_fin
 WHERE u.hora_salida IS NOT NULL
 GROUP BY d.id, d.apellidos, d.nombres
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
