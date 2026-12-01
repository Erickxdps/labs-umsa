# Guía de Despliegue en Google Cloud — Sistema de Control de Uso de Laboratorios

Esta guía explica paso a paso cómo desplegar el **Sistema de Control de Uso de Laboratorios — Informática UMSA** en una máquina virtual (VM) gratuita de **Google Cloud Platform (GCP)** desde **Linux Mint**, pensada para personas sin experiencia previa en administración de servidores en la nube.

---

## 1. Qué se va a desplegar y consideraciones de costo

El despliegue utiliza dos scripts incluidos en la carpeta `deploy/` del repositorio:

- **`deploy/gcp_crear_vm.sh`** (se ejecuta en su computadora local): crea la máquina virtual en Google Cloud, configura las reglas de cortafuegos, sube el proyecto y permite encender, apagar o conectarse por SSH a la VM.
- **`deploy/instalar_vm.sh`** (se ejecuta automáticamente dentro de la VM): instala y configura el entorno completo en Ubuntu 24.04 LTS.

### Componentes que quedan instalados dentro de la VM

| Componente | Detalle de configuración |
| :--- | :--- |
| **Sistema operativo** | Ubuntu 24.04 LTS (`ubuntu-2404-lts-amd64`), zona horaria `America/La_Paz` |
| **Memoria swap** | Archivo `/swapfile` de 1 GB (complementa el 1 GB de RAM de la instancia `e2-micro`) |
| **Base de datos** | PostgreSQL (paquete `postgresql` y `postgresql-contrib`), base `labs_umsa`, rol `labs_app` con contraseña aleatoria guardada en `/opt/labs-umsa/.env`, ajustado para 1 GB de RAM (`shared_buffers = 128MB`, `work_mem = 4MB`, `maintenance_work_mem = 64MB`, `effective_cache_size = 512MB`, `max_connections = 40`, `timezone = 'America/La_Paz'`). Por defecto solo escucha en `localhost`. |
| **Aplicación web** | Código instalado en `/opt/labs-umsa` con entorno virtual `/opt/labs-umsa/.venv`, ejecutado bajo el usuario de sistema `labsapp` mediante `waitress-serve` en `127.0.0.1:8000` (4 hilos) y gestionado por el servicio `systemd` `labs-umsa`. |
| **Servidor web** | `nginx` como proxy inverso en el puerto `80` (`/etc/nginx/sites-available/labs-umsa`), sirviendo archivos estáticos desde `/opt/labs-umsa/app/static/` y reenviando las peticiones a `127.0.0.1:8000`. |
| **Respaldos automáticos** | Tarea programada en `/etc/cron.d/labs-umsa-respaldo` que ejecuta `pg_dump -Fc` todos los días a las **03:00** en `/var/backups/labs-umsa/` y conserva los últimos **14 días**. |
| **Cortafuegos local (`ufw`)** | Permite `OpenSSH` y el puerto `80/tcp` (y `5432/tcp` únicamente si usted autoriza una IP específica). |

### Condiciones del nivel gratuito (*Always Free*) y control de gastos

Para mantenerse dentro del nivel gratuito de Google Cloud, el script `deploy/gcp_crear_vm.sh` crea la instancia con estos parámetros:

- **Tipo de máquina:** `e2-micro` (una sola instancia).
- **Zona:** `us-central1-a` (región `us-central1`, válida junto con `us-east1` y `us-west1`).
- **Disco de arranque:** `pd-standard` de `30 GB`.

> **Importante sobre costos:** Aunque la instancia `e2-micro` y el disco estándar de 30 GB entran en el nivel gratuito, **la dirección IP pública externa puede generar un cobro de unos pocos centavos por hora mientras la VM permanece encendida**. Para evitar gastos innecesarios, configure la alerta de presupuesto de 1 USD (sección 3) y apague la VM siempre que no la esté utilizando (sección 11).

---

## 2. Crear cuenta y proyecto en Google Cloud

Si ya dispone de una cuenta y un proyecto en Google Cloud con facturación habilitada, puede pasar a la sección 3.

1. Abra su navegador e ingrese a [https://console.cloud.google.com](https://console.cloud.google.com).
2. Inicie sesión con su cuenta de Google y acepte los términos del servicio.
3. Si es su primera vez, Google Cloud le solicitará configurar una **cuenta de facturación** (tarjeta de débito o crédito). Este requisito es necesario para habilitar Compute Engine, incluso al usar el nivel gratuito.
4. En la barra superior, haga clic en el selector de proyectos y seleccione **Proyecto nuevo (New Project)**:
   - Asigne un nombre descriptivo (por ejemplo, `Labs UMSA`).
   - Anote el **ID del proyecto** que genera Google Cloud (por ejemplo, `proyecto-iam-515722`).
   - Haga clic en **Crear**.
5. Seleccione el proyecto recién creado en la barra superior y verifique en el menú **Facturación (Billing)** que esté vinculado a su cuenta de facturación.

> El script `deploy/gcp_crear_vm.sh` utiliza por defecto el ID de proyecto `proyecto-iam-515722`. Si su proyecto tiene un ID diferente, deberá indicarlo al ejecutar los comandos anteponiendo `PROYECTO=su-id-de-proyecto` (como se muestra en la sección 6).

---

## 3. Crear una alerta de presupuesto de 1 USD

Antes de crear la máquina virtual, configure una alerta para recibir un aviso por correo si llegara a producirse algún cargo mínimo:

1. En la consola web de Google Cloud ([https://console.cloud.google.com](https://console.cloud.google.com)), abra el menú lateral izquierdo y seleccione **Facturación (Billing)**.
2. En el menú de la izquierda de Facturación, haga clic en **Presupuestos y alertas (Budgets & alerts)**.
3. Haga clic en **Crear presupuesto (Create budget)**.
4. En **Alcance (Scope)**:
   - Escriba un nombre, por ejemplo: `Alerta labs-umsa 1 USD`.
   - En **Proyectos**, seleccione su proyecto (o todos los proyectos).
   - En **Servicios**, deje seleccionados todos los servicios.
   - Haga clic en **Siguiente**.
5. En **Importe (Amount)**:
   - En **Tipo de presupuesto**, elija **Importe especificado (Specified amount)**.
   - En **Importe objetivo**, ingrese **`1`** (1 USD mensual).
   - Haga clic en **Siguiente**.
6. En **Acciones (Actions)**:
   - Verifique los umbrales de alerta (por defecto 50 %, 90 % y 100 % del presupuesto).
   - Marque la opción para enviar alertas por correo electrónico a los administradores y usuarios de facturación.
7. Haga clic en **Finalizar (Finish)**.

> **Nota:** La alerta de presupuesto envía notificaciones por correo electrónico, pero **no apaga la máquina virtual automáticamente**. Recuerde apagarla manualmente al terminar sus pruebas o presentaciones.

---

## 4. Instalar Google Cloud CLI (`gcloud`) en Linux Mint

Abra una terminal en su computadora con Linux Mint y ejecute los siguientes comandos para instalar la herramienta oficial `gcloud`:

1. **Instalar paquetes necesarios para repositorios HTTPS:**

   ```bash
   sudo apt-get update
   sudo apt-get install -y apt-transport-https ca-certificates gnupg curl
   ```

2. **Importar la clave pública oficial de Google Cloud:**

   ```bash
   curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg | \
     sudo gpg --dearmor -o /usr/share/keyrings/cloud.google.gpg
   ```

3. **Agregar el repositorio de Google Cloud CLI:**

   ```bash
   echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] https://packages.cloud.google.com/apt cloud-sdk main" | \
     sudo tee /etc/apt/sources.list.d/google-cloud-sdk.list
   ```

4. **Actualizar índices e instalar `google-cloud-cli`:**

   ```bash
   sudo apt-get update
   sudo apt-get install -y google-cloud-cli
   ```

5. **Verificar la instalación:**

   ```bash
   gcloud --version
   ```

---

## 5. Iniciar sesión con `gcloud auth login`

Para que los scripts puedan crear y administrar la VM en su cuenta, inicie sesión desde la terminal:

```bash
gcloud auth login
```

Se abrirá una ventana en su navegador web solicitando que elija su cuenta de Google y otorgue permisos a **Google Cloud SDK**. Una vez aceptado, la terminal confirmará que la sesión quedó activa.

Si desea confirmar la cuenta conectada, ejecute:

```bash
gcloud auth list
```

---

## 6. Crear la VM y subir la aplicación

Ubíquese en la carpeta raíz del proyecto `labs-umsa` en su computadora local.

> Si su proyecto en Google Cloud tiene un ID distinto a `proyecto-iam-515722`, anteponga `PROYECTO=su-id-de-proyecto` a cada comando (por ejemplo: `PROYECTO=mi-proyecto-123 ./deploy/gcp_crear_vm.sh crear`). También puede sobreescribir `ZONA` (por defecto `us-central1-a`) y `VM` (por defecto `vm-labs-umsa`).

### Paso 6.1: Crear la máquina virtual y la regla de firewall HTTP

```bash
./deploy/gcp_crear_vm.sh crear
```

Este comando realiza las siguientes acciones en Google Cloud:

1. Habilita la API de Compute Engine (`compute.googleapis.com`).
2. Crea la instancia `vm-labs-umsa` de tipo `e2-micro` en `us-central1-a`, con Ubuntu 24.04 LTS, disco `pd-standard` de 30 GB y la etiqueta de red `labs-web`.
3. Crea la regla de cortafuegos `labs-permitir-http` que permite tráfico entrante por el puerto `tcp:80` hacia instancias con la etiqueta `labs-web`.

Espere unos segundos a que termine y aparezca el mensaje `VM creada. Ahora: ./deploy/gcp_crear_vm.sh subir`.

### Paso 6.2: Subir el proyecto e instalar todos los servicios

```bash
./deploy/gcp_crear_vm.sh subir
```

Este comando:

1. Empaqueta el proyecto local en `/tmp/labs-umsa.tgz` excluyendo archivos locales o temporales (`.venv`, `.pgdata`, `.env`, `.git`, `__pycache__` e `investigacion`).
2. Transfiere el paquete a la VM con `gcloud compute scp`.
3. Se conecta por SSH, descomprime el código en `~/labs-umsa` y ejecuta `sudo bash ~/labs-umsa/deploy/instalar_vm.sh`.

La primera ejecución tarda unos minutos mientras se instalan PostgreSQL, Python, `nginx` y las dependencias de `requirements.txt`. Al concluir correctamente, verá un mensaje similar a:

```text
Listo. Sistema disponible en http://<IP_EXTERNA>/

Siguientes pasos (una sola vez):
  1) Crear el administrador:
       sudo -u labsapp /opt/labs-umsa/.venv/bin/python /opt/labs-umsa/scripts/init_db.py --admin admin
  2) Cargar los datos reales del SSA (con las fechas del calendario oficial):
       sudo -u labsapp /opt/labs-umsa/.venv/bin/python /opt/labs-umsa/scripts/cargar_reales.py \
           --gestion "II/2026" --inicio AAAA-MM-DD --fin AAAA-MM-DD \
           --gestion-anterior "I/2026" --inicio-anterior AAAA-MM-DD --fin-anterior AAAA-MM-DD
```

Para consultar en cualquier momento el estado y la dirección IP pública externa (`natIP`) de su VM, ejecute:

```bash
./deploy/gcp_crear_vm.sh estado
```

---

## 7. Crear el usuario administrador y cargar los datos reales en la VM

Estos pasos se realizan **una sola vez** después de la primera instalación, dentro de la máquina virtual.

1. **Conéctese por SSH a la VM:**

   ```bash
   ./deploy/gcp_crear_vm.sh ssh
   ```

2. **Cree la cuenta de administrador (`admin`):**

   Ejecute el comando exacto indicado por `instalar_vm.sh`:

   ```bash
   sudo -u labsapp /opt/labs-umsa/.venv/bin/python /opt/labs-umsa/scripts/init_db.py --admin admin
   ```

   El asistente le pedirá escribir una contraseña para `admin` (debe tener al menos 8 caracteres).

3. **Cargue los datos reales del SSA:**

   La plantilla que imprime `instalar_vm.sh` es:

   ```bash
   sudo -u labsapp /opt/labs-umsa/.venv/bin/python /opt/labs-umsa/scripts/cargar_reales.py \
       --gestion "II/2026" --inicio AAAA-MM-DD --fin AAAA-MM-DD \
       --gestion-anterior "I/2026" --inicio-anterior AAAA-MM-DD --fin-anterior AAAA-MM-DD
   ```

   Aplicando las fechas oficiales del calendario académico UMSA 2026 (Res. H.C.U. N.º 500/2025) ejecute:

   ```bash
   sudo -u labsapp /opt/labs-umsa/.venv/bin/python /opt/labs-umsa/scripts/cargar_reales.py \
       --gestion "II/2026" --inicio 2026-08-03 --fin 2026-12-18 \
       --gestion-anterior "I/2026" --inicio-anterior 2026-02-02 --fin-anterior 2026-06-20
   ```

   Al finalizar, el script informará la carga de:
   - **8 laboratorios:** `LASIN 1`, `LASIN 2`, `LASIN 3`, `P3-Lab1`, `P3-Lab2`, `P3-Lab3`, `P3-Lab4` y `P4-Lab1` (capacidad: 70 puestos en las salas LASIN y 50 en las demás).
   - **23 docentes**, **20 materias** y **18 bloques de horario en laboratorio**.
   - **Gestiones:** `I/2026` (`02/02/2026` al `20/06/2026`) y `II/2026` (`03/08/2026` al `18/12/2026`, marcada como activa).
   - **Cuentas de docente:** creadas automáticamente con el formato inicial del nombre + primer apellido (por ejemplo, `mmorales`) y una **contraseña aleatoria distinta para cada docente**, guardada en `/opt/labs-umsa/cuentas_docentes.csv` (permisos 600, nunca se sube al repositorio). Entregue a cada docente su contraseña; luego puede cambiarla en **Cambiar contraseña** (`/mi-cuenta`). Para ver el archivo: `sudo cat /opt/labs-umsa/cuentas_docentes.csv`.

4. **Salga de la sesión SSH:**

   ```bash
   exit
   ```

5. **Verifique el acceso web:** abra `http://<IP_EXTERNA>/` en su navegador e inicie sesión con el usuario `admin` y la contraseña que definió.

---

## 8. Cómo mostrar al docente que PostgreSQL corre dentro de la VM

### Método 1: Verificación directa por SSH (recomendado)

1. Conéctese a la máquina virtual desde su terminal local:

   ```bash
   ./deploy/gcp_crear_vm.sh ssh
   ```

2. Muestre que el servicio de PostgreSQL está activo y ejecutándose dentro de la VM:

   ```bash
   systemctl status postgresql
   ```

   Verifique también la configuración específica aplicada por el instalador:

   ```bash
   cat /etc/postgresql/*/main/conf.d/labs-umsa.conf
   ```

3. Ingrese a la consola interactiva `psql` como superusuario `postgres` sobre la base `labs_umsa`:

   ```bash
   sudo -u postgres psql -d labs_umsa
   ```

4. Dentro de `psql`, puede ejecutar consultas para comprobar la versión del motor, la zona horaria, las tablas y los datos reales cargados:

   ```sql
   SELECT version();
   SELECT current_database(), current_setting('TimeZone'), now();
   \dt
   SELECT codigo, nombre, capacidad FROM laboratorio ORDER BY codigo;
   SELECT count(*) AS total_docentes FROM docente;
   SELECT gestion, dia, hora_inicio, hora_fin, lab_codigo, sigla, paralelo, docente
     FROM v_horario_detalle
    LIMIT 10;
   ```

   Para salir de `psql`, escriba `\q` y presione Enter.

### Método 2 (opcional): Conexión remota con DBeaver o pgAdmin

Por seguridad, PostgreSQL solo acepta conexiones locales (`listen_addresses = 'localhost'`) y el puerto `5432` está cerrado hacia internet. Si necesita conectarse desde **DBeaver** o **pgAdmin** en su computadora durante una defensa o demostración:

1. **Abra el puerto `5432` en Google Cloud solo para su IP pública actual** (desde su computadora local):

   ```bash
   ./deploy/gcp_crear_vm.sh abrir-postgres
   ```

   El script detecta su IP pública actual mediante `https://ifconfig.me`, crea o actualiza la regla de firewall `labs-postgres-mi-ip` para `tcp:5432` restringida a `<SU_IP>/32`, e imprime el comando exacto que debe ejecutar a continuación.

2. **Reaplique la configuración en la VM autorizando únicamente esa IP:**

   ```bash
   IP_PERMITIDA=<SU_IP> ./deploy/gcp_crear_vm.sh subir
   ```

   Esto ajusta `listen_addresses = '*'` en `labs-umsa.conf`, agrega la línea `hostssl labs_umsa labs_app <SU_IP>/32 scram-sha-256` en `pg_hba.conf` y habilita el puerto `5432/tcp` en `ufw` únicamente desde `<SU_IP>`.

3. **Obtenga la contraseña del usuario `labs_app` dentro de la VM:**

   ```bash
   ./deploy/gcp_crear_vm.sh ssh
   sudo cat /opt/labs-umsa/.env
   ```

   En la línea `DATABASE_URL=postgresql://labs_app:<CONTRASEÑA>@localhost:5432/labs_umsa`, copie el valor de `<CONTRASEÑA>`.

4. **Configure la conexión en DBeaver (o pgAdmin):**
   - **Servidor / Host:** IP pública externa de la VM (consulte con `./deploy/gcp_crear_vm.sh estado`).
   - **Puerto:** `5432`.
   - **Base de datos:** `labs_umsa`.
   - **Usuario:** `labs_app`.
   - **Contraseña:** la contraseña obtenida de `/opt/labs-umsa/.env`.
   - **SSL:** habilitado (por ejemplo, modo `require`), ya que `pg_hba.conf` exige `hostssl` con autenticación `scram-sha-256`.

5. **Cierre el acceso remoto al terminar la demostración:**

   Ejecute nuevamente desde su computadora local (sin `IP_PERMITIDA`):

   ```bash
   ./deploy/gcp_crear_vm.sh subir
   ```

   Esto devuelve `listen_addresses` a `localhost` y retira la regla `# labs-umsa remoto` de `pg_hba.conf`. Si desea además retirar las reglas de cortafuegos del puerto `5432`:
   - En Google Cloud (desde su computadora local):

     ```bash
     gcloud --project=proyecto-iam-515722 compute firewall-rules delete labs-postgres-mi-ip
     ```

   - En `ufw` (dentro de la VM): liste las reglas numeradas con `sudo ufw status numbered` y elimine la correspondiente al puerto `5432` con `sudo ufw delete <NUMERO>`.

---

## 9. Respaldos y restauración con `pg_restore`

### Respaldos automáticos diarios

El instalador configura `/etc/cron.d/labs-umsa-respaldo` para respaldar la base de datos todos los días a las **03:00** (hora de Bolivia) en formato personalizado (`-Fc`) y eliminar automáticamente los archivos con más de 14 días de antigüedad:

```text
0 3 * * * postgres pg_dump -Fc labs_umsa > /var/backups/labs-umsa/labs_umsa_$(date +\%F).dump && find /var/backups/labs-umsa -name '*.dump' -mtime +14 -delete
```

Para listar los respaldos disponibles dentro de la VM:

```bash
sudo ls -lh /var/backups/labs-umsa/
```

### Crear un respaldo manual inmediato

Dentro de la VM:

```bash
sudo -u postgres bash -c 'pg_dump -Fc labs_umsa > /var/backups/labs-umsa/labs_umsa_manual_$(date +%F_%H%M).dump'
```

### Restaurar un respaldo con `pg_restore`

Para restaurar la base `labs_umsa` a partir de un archivo `.dump` dentro de la VM:

1. **Detenga la aplicación web** para que no haya conexiones abiertas durante la restauración:

   ```bash
   sudo systemctl stop labs-umsa
   ```

2. **Ejecute `pg_restore`** indicando el archivo de respaldo deseado:

   ```bash
   sudo -u postgres pg_restore -d labs_umsa --clean --if-exists /var/backups/labs-umsa/labs_umsa_AAAA-MM-DD.dump
   ```

3. **Inicie nuevamente la aplicación y verifique su estado:**

   ```bash
   sudo systemctl start labs-umsa
   sudo systemctl status labs-umsa
   ```

---

## 10. Actualizar la aplicación

Cuando realice cambios en el código del proyecto en su computadora local y desee publicarlos en la VM, simplemente vuelva a ejecutar:

```bash
./deploy/gcp_crear_vm.sh subir
```

El proceso es **idempotente**:

- Conserva intactos el archivo `/opt/labs-umsa/.env` (contraseña de la base y `SECRET_KEY`) y todos los datos almacenados en PostgreSQL.
- Sincroniza los archivos nuevos o modificados en `/opt/labs-umsa` con `rsync --delete` (respetando `.venv` y `.env`).
- Actualiza las dependencias de `requirements.txt` en `/opt/labs-umsa/.venv`.
- Ejecuta `scripts/init_db.py` sin borrar datos.
- Reinicia el servicio `labs-umsa`, recarga `nginx` y comprueba que `http://127.0.0.1/login` responda correctamente.

---

## 11. Apagar y encender la VM para no generar gastos

Para evitar cargos por el uso de la dirección IP externa cuando no esté usando el sistema, administre el estado de la VM desde su computadora local:

- **Apagar la VM:**

  ```bash
  ./deploy/gcp_crear_vm.sh apagar
  ```

- **Encender la VM:**

  ```bash
  ./deploy/gcp_crear_vm.sh encender
  ```

- **Consultar el estado y la IP pública actual:**

  ```bash
  ./deploy/gcp_crear_vm.sh estado
  ```

> **Importante:** Al apagar y volver a encender una instancia sin IP estática, Google Cloud puede asignarle una **nueva dirección IP externa (`natIP`)**. Ejecute siempre `./deploy/gcp_crear_vm.sh estado` después de encender la VM para conocer la dirección `http://<IP_EXTERNA>/` vigente.

---

## 12. Solución de problemas

La mayoría de los diagnósticos se realizan conectándose primero a la VM con `./deploy/gcp_crear_vm.sh ssh`.

### 1. La aplicación no responde o `nginx` devuelve `502 Bad Gateway`

Revise el estado y los últimos registros del servicio `labs-umsa`:

```bash
sudo systemctl status labs-umsa
sudo journalctl -u labs-umsa -n 50 --no-pager
```

Para ver los registros en tiempo real mientras reproduce el problema:

```bash
sudo journalctl -u labs-umsa -f
```

Verifique también que PostgreSQL esté activo (el servicio `labs-umsa` depende de `postgresql.service`):

```bash
sudo systemctl status postgresql
```

Si la aplicación está en marcha, puede probar su respuesta directamente dentro de la VM:

```bash
curl -I http://127.0.0.1:8000/login
curl -I http://127.0.0.1/login
```

### 2. Errores en `nginx` o el sitio no carga en el puerto 80

Verifique la sintaxis de configuración de `nginx`, su estado y sus registros de error:

```bash
sudo nginx -t
sudo systemctl status nginx
sudo tail -n 50 /var/log/nginx/error.log
```

Si todo está correcto dentro de la VM pero no logra entrar desde su navegador:

- Confirme desde su computadora local que la VM esté en estado `RUNNING` y verifique su IP actual con `./deploy/gcp_crear_vm.sh estado`.
- Asegúrese de ingresar con **`http://`** y no `https://` (la configuración inicial atiende en el puerto `80`).
- Verifique dentro de la VM que `ufw` tenga habilitado el puerto `80/tcp`:

  ```bash
  sudo ufw status verbose
  ```

### 3. DBeaver o pgAdmin no logra conectarse a PostgreSQL (puerto 5432)

- Verifique que ejecutó ambos pasos desde su computadora local: `./deploy/gcp_crear_vm.sh abrir-postgres` y luego `IP_PERMITIDA=<SU_IP> ./deploy/gcp_crear_vm.sh subir`.
- Confirme que su conexión en DBeaver/pgAdmin tenga **SSL habilitado** (requerido por la regla `hostssl` en `pg_hba.conf`).
- Si reinició su router o cambió de red, su IP pública pudo haber cambiado; repita `abrir-postgres` y el comando `subir` con la nueva IP.

### 4. Lentitud o falta de memoria en la instancia `e2-micro`

Verifique el uso de RAM y de la memoria swap de 1 GB configurada por el instalador:

```bash
free -h
swapon --show
```

### 5. Error al crear la contraseña del administrador

El script `scripts/init_db.py --admin` requiere una contraseña de **al menos 8 caracteres**. Si ingresa una más corta, el comando se cancela y deberá ejecutarlo nuevamente con una clave válida.
