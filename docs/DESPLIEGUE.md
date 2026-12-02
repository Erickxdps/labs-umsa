# Guía de Despliegue en Azure for Students — Sistema de Control de Uso de Laboratorios

Esta guía explica paso a paso cómo desplegar el **Sistema de Control de Uso de Laboratorios — Informática UMSA** en una máquina virtual (VM) de **Microsoft Azure for Students** desde **Linux Mint 22** (basado en Ubuntu 24.04 `noble`), pensada para personas sin experiencia previa en administración de servidores en la nube.

---

## 1. Por qué Azure for Students y qué se va a desplegar

**Azure for Students** es la opción principal recomendada para este proyecto por las siguientes razones:

- **100 USD de crédito gratuito** (vigentes durante 12 meses), activables con su **correo institucional** universitario.
- **No requiere tarjeta de crédito ni débito** para registrarse ni para crear recursos.
- **Sin cobros sorpresa:** si el crédito llegara a agotarse, los servicios simplemente se detienen y **no se realiza ningún cobro**.

El despliegue utiliza dos scripts incluidos en la carpeta `deploy/` del repositorio:

- **`deploy/azure_crear_vm.sh`** (se ejecuta en su computadora local): crea el grupo de recursos y la máquina virtual en Azure, abre el puerto HTTP, sube el proyecto y permite encender, apagar, consultar el estado, conectarse por SSH o eliminar todo el entorno.
- **`deploy/instalar_vm.sh`** (se ejecuta automáticamente dentro de la VM): instala y configura el entorno completo en Ubuntu 24.04 LTS.

### Componentes que quedan instalados dentro de la VM

| Componente | Detalle de configuración |
| :--- | :--- |
| **Sistema operativo** | Ubuntu 24.04 LTS (`Ubuntu2404`), zona horaria `America/La_Paz` |
| **Memoria swap** | Archivo `/swapfile` de 1 GB (complementa el 1 GB de RAM de la instancia `Standard_B2ats_v2`) |
| **Base de datos** | PostgreSQL (paquetes `postgresql` y `postgresql-contrib`), base `labs_umsa`, rol `labs_app` con contraseña aleatoria guardada en `/opt/labs-umsa/.env`, ajustado para 1 GB de RAM (`shared_buffers = 128MB`, `work_mem = 4MB`, `maintenance_work_mem = 64MB`, `effective_cache_size = 512MB`, `max_connections = 40`, `timezone = 'America/La_Paz'`). Por defecto solo escucha en `localhost`. |
| **Aplicación web** | Código instalado en `/opt/labs-umsa` con entorno virtual `/opt/labs-umsa/.venv`, ejecutado bajo el usuario de sistema `labsapp` mediante `waitress-serve` en `127.0.0.1:8000` (4 hilos) y gestionado por el servicio `systemd` `labs-umsa`. |
| **Servidor web** | `nginx` como proxy inverso en el puerto `80` (`/etc/nginx/sites-available/labs-umsa`), sirviendo archivos estáticos desde `/opt/labs-umsa/app/static/` y reenviando las peticiones a `127.0.0.1:8000`. |
| **Respaldos automáticos** | Tarea programada en `/etc/cron.d/labs-umsa-respaldo` que ejecuta `pg_dump -Fc` todos los días a las **03:00** en `/var/backups/labs-umsa/` y conserva los últimos **14 días**. |
| **Cortafuegos local (`ufw`)** | Permite `OpenSSH` y el puerto `80/tcp` (y `5432/tcp` únicamente si usted autoriza una IP específica). |

### Parámetros de la VM para cuidar su crédito

El script `deploy/azure_crear_vm.sh` crea la instancia con una configuración pensada para prácticamente no consumir sus 100 USD de crédito:

- **Tamaño de VM:** `Standard_B2ats_v2` (2 vCPU, 1 GB de RAM; en `chilecentral` la `Standard_B1s` figura como no disponible para la suscripción), con **750 horas/mes incluidas** en los servicios gratuitos de Azure.
- **Disco del sistema:** Premium SSD (`Premium_LRS`) de **64 GB (P6)**, incluido en los servicios gratuitos.
- **IP pública:** SKU `Standard` **estática**. Descuenta apenas unos centavos del crédito y **NO cambia al apagar y encender la VM**.

> **Importante:** Apague siempre la VM con `./deploy/azure_crear_vm.sh apagar` cuando no la esté utilizando. Ese comando **desasigna** la máquina virtual (`az vm deallocate`) para dejar de consumir horas de cómputo; apagarla solo desde dentro de Linux (por ejemplo con `sudo poweroff`) mantiene los recursos asignados y sigue descontando cómputo.

---

## 2. Activar Azure for Students

Si ya tiene activa su suscripción **Azure for Students**, puede pasar directamente a la sección 3.

1. Abra su navegador e ingrese a la página oficial de [Azure for Students](https://azure.microsoft.com/free/students).
2. Haga clic en **Activar ahora** (*Activate now* / *Start Free*).
3. Inicie sesión con su **cuenta de Microsoft** (por ejemplo, Outlook o Hotmail). Si no tiene una, puede crearla en ese momento.
4. En la pantalla de verificación académica, confirme su condición de estudiante:
   - Ingrese su **correo institucional** de la universidad y siga el enlace o código de verificación enviado a esa dirección.
   - *Alternativa:* si el dominio de su correo institucional no es reconocido automáticamente, puede verificar su estado iniciando sesión con **GitHub Education** (si ya cuenta con el *GitHub Student Developer Pack*) o adjuntando un comprobante académico vigente según las opciones que muestre el formulario.
5. Complete sus datos de perfil (nombre y número de teléfono para verificación por SMS o llamada), acepte los términos de la suscripción y envíe el formulario.
6. Una vez aprobada la verificación, se creará automáticamente su suscripción **Azure for Students** con 100 USD de crédito sin necesidad de ingresar ninguna tarjeta.

---

## 3. Instalar Azure CLI (`az`) en Linux Mint 22

Abra una terminal en su computadora con **Linux Mint 22** (basado en Ubuntu 24.04 `noble`) y siga el método oficial de Microsoft para instalar la herramienta `az`:

1. **Actualizar índices e instalar paquetes necesarios:**

   ```bash
   sudo apt-get update
   sudo apt-get install -y apt-transport-https ca-certificates curl gnupg lsb-release
   ```

2. **Descargar e instalar la clave de firma oficial de Microsoft:**

   ```bash
   sudo mkdir -p /etc/apt/keyrings
   curl -sLS https://packages.microsoft.com/keys/microsoft.asc | \
     gpg --dearmor | sudo tee /etc/apt/keyrings/microsoft.gpg > /dev/null
   sudo chmod go+r /etc/apt/keyrings/microsoft.gpg
   ```

3. **Agregar el repositorio oficial de Azure CLI para Ubuntu 24.04 (`noble`):**

   > **Nota para Linux Mint 22:** En Linux Mint, el comando `lsb_release -cs` devuelve el nombre en clave de Mint y no el de Ubuntu. Como Linux Mint 22 se basa en Ubuntu 24.04, se indica directamente `Suites: noble`:

   ```bash
   echo "Types: deb
   URIs: https://packages.microsoft.com/repos/azure-cli/
   Suites: noble
   Components: main
   Architectures: $(dpkg --print-architecture)
   Signed-by: /etc/apt/keyrings/microsoft.gpg" | \
     sudo tee /etc/apt/sources.list.d/azure-cli.sources
   ```

4. **Actualizar índices e instalar `azure-cli`:**

   ```bash
   sudo apt-get update
   sudo apt-get install -y azure-cli
   ```

5. **Verificar la instalación:**

   ```bash
   az --version
   ```

---

## 4. Iniciar sesión con `az login` y seleccionar la suscripción

Para que el script pueda crear y administrar la VM en su cuenta, inicie sesión desde la terminal:

```bash
az login
```

Se abrirá una ventana en su navegador web solicitando que elija la cuenta de Microsoft donde activó **Azure for Students**. Una vez completado el inicio de sesión, vuelva a la terminal.

Si tiene **varias cuentas o suscripciones** asociadas en Azure, verifique cuál está seleccionada por defecto:

```bash
az account list -o table
```

Si la columna `IsDefault` no marca como `True` a **Azure for Students**, selecciónela explícitamente con:

```bash
az account set --subscription "Azure for Students"
```

---

## 5. Crear la VM y subir la aplicación

Ubíquese en la carpeta raíz del proyecto `labs-umsa` en su computadora local.

### Subcomandos y variables del script `deploy/azure_crear_vm.sh`

El script admite los siguientes subcomandos:

| Subcomando | Qué hace |
| :--- | :--- |
| `crear` | Crea el grupo de recursos, la VM Ubuntu 24.04, el disco, la IP pública Standard estática, el NSG y abre el puerto `80`. |
| `subir` | Empaqueta el proyecto local, lo copia por `scp` a la VM y ejecuta `deploy/instalar_vm.sh`. Sirve tanto para la instalación inicial como para actualizar. |
| `estado` | Muestra el nombre de la VM, su estado de energía (`VM running` / `VM deallocated`) y su IP pública. |
| `encender` | Enciende la VM (`az vm start`) y muestra la URL `http://<IP>/`. |
| `apagar` | Desasigna la VM (`az vm deallocate`) para dejar de consumir horas de cómputo. |
| `ssh` | Abre una sesión SSH en la VM como usuario `azureuser`. |
| `abrir-postgres` | Crea una regla en el NSG para permitir el puerto `5432` únicamente desde su IP pública actual (para pgAdmin/DBeaver). |
| `borrar` | Elimina el grupo de recursos completo (`az group delete`), incluyendo VM, disco, IP y reglas de red (pide confirmación). |

También puede personalizar el despliegue anteponiendo cualquiera de estas variables opcionales:

| Variable | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `REGION` | `chilecentral` | Región de Azure donde se crea el grupo de recursos y la VM (se usa en `crear`). |
| `GRUPO` | `rg-labs-umsa` | Nombre del grupo de recursos de Azure. |
| `VM` | `vm-labs-umsa` | Nombre de la máquina virtual (el NSG toma el nombre `${VM}-nsg`). |
| `TAMANO` | `Standard_B2ats_v2` | Tamaño de la máquina virtual (se usa en `crear`). |

> Si cambia `GRUPO` o `VM`, deberá anteponer esas mismas variables en los comandos posteriores (`subir`, `estado`, `ssh`, `apagar`, etc.).

### Paso 5.1: Crear la máquina virtual y abrir el puerto HTTP

```bash
./deploy/azure_crear_vm.sh crear
```

Este comando realiza las siguientes acciones en Azure:

1. Crea el grupo de recursos `rg-labs-umsa` en la región `chilecentral` (Santiago de Chile, la más cercana a Bolivia).
2. Crea la VM `vm-labs-umsa` (`Ubuntu2404`, tamaño `Standard_B2ats_v2`, usuario `azureuser`, generando llaves SSH si aún no existen en su equipo), con disco `Premium_LRS` de 64 GB, IP pública `Standard` estática y grupo de seguridad de red `vm-labs-umsa-nsg`.
3. Abre el puerto `80` (prioridad `900`) para acceso web HTTP.

Al finalizar verá un mensaje similar a: `VM creada en http://<IP>/ (aún vacía). Ahora: ./deploy/azure_crear_vm.sh subir`.

#### Si falla la creación por política de región o falta de capacidad

En suscripciones de **Azure for Students**, Microsoft restringe las regiones disponibles según el momento y la cuenta:

- **Error `RequestDisallowedByPolicy` (región no permitida en su suscripción):** pruebe crear la VM en otra región, consulte las permitidas con `az policy assignment list --query "[].parameters" -o json` (en Azure for Students suelen ser pocas, por ejemplo `westus2` o `canadacentral`):

  ```bash
  REGION=westus2 ./deploy/azure_crear_vm.sh crear
  ```

- **Error por falta de capacidad o tamaño no disponible (`SkuNotAvailable`, `NotAvailableForSubscription`):** pruebe otro tamaño de la serie B, por ejemplo `Standard_B1s` o `Standard_B2als_v2`:

  ```bash
  TAMANO=Standard_B1s ./deploy/azure_crear_vm.sh crear
  ```

  *(Puede combinar ambas variables en un mismo comando si hace falta, por ejemplo: `REGION=westus2 TAMANO=Standard_B2ats_v2 ./deploy/azure_crear_vm.sh crear`.)*

### Paso 5.2: Subir el proyecto e instalar todos los servicios

```bash
./deploy/azure_crear_vm.sh subir
```

Este comando:

1. Empaqueta el proyecto local en `/tmp/labs-umsa.tgz` excluyendo archivos locales o temporales (`.venv`, `.pgdata`, `.env`, `.git`, `__pycache__`, `investigacion` y `cuentas_docentes.csv`).
2. Transfiere el paquete a la VM con `scp` como `azureuser`.
3. Se conecta por SSH, descomprime el código en `~/labs-umsa` y ejecuta `sudo bash ~/labs-umsa/deploy/instalar_vm.sh`.

La primera ejecución tarda unos minutos mientras se instalan PostgreSQL, Python, `nginx` y las dependencias de `requirements.txt`. Al concluir correctamente, verá un mensaje similar a:

```text
Listo. Sistema disponible en http://<IP>/

Siguientes pasos (una sola vez):
  1) Crear el administrador:
       sudo -u labsapp /opt/labs-umsa/.venv/bin/python /opt/labs-umsa/scripts/init_db.py --admin admin
  2) Cargar los datos reales del SSA (con las fechas del calendario oficial):
       sudo -u labsapp /opt/labs-umsa/.venv/bin/python /opt/labs-umsa/scripts/cargar_reales.py \
           --gestion "II/2026" --inicio AAAA-MM-DD --fin AAAA-MM-DD \
           --gestion-anterior "I/2026" --inicio-anterior AAAA-MM-DD --fin-anterior AAAA-MM-DD
```

Para consultar en cualquier momento el estado y la dirección IP pública de su VM, ejecute:

```bash
./deploy/azure_crear_vm.sh estado
```

---

## 6. Crear el usuario administrador y cargar los datos reales en la VM

Estos pasos se realizan **una sola vez** después de la primera instalación, dentro de la máquina virtual.

1. **Conéctese por SSH a la VM:**

   ```bash
   ./deploy/azure_crear_vm.sh ssh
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

5. **Verifique el acceso web:** abra `http://<IP>/` en su navegador e inicie sesión con el usuario `admin` y la contraseña que definió.

---

## 6 bis. Nombre de dominio gratuito y HTTPS

En lugar de entrar por la IP, Azure da gratis un nombre del tipo `<etiqueta>.<región>.cloudapp.azure.com`. El sistema desplegado usa **https://labs-umsa.chilecentral.cloudapp.azure.com**.

1. Asigne el nombre a la IP pública (por defecto la etiqueta es `labs-umsa`; cámbiela con `ETIQUETA=otro-nombre`):

   ```bash
   ./deploy/azure_crear_vm.sh dominio
   ```

2. Reinstale indicando ese nombre en `DOMINIO`. El instalador obtiene un certificado gratuito de **Let's Encrypt** con `certbot`, abre el puerto 443 en `ufw`, redirige todo el tráfico `http` (incluida la IP) hacia `https://` y activa `SESSION_COOKIE_SECURE=1` para que la cookie de sesión solo viaje cifrada:

   ```bash
   DOMINIO=labs-umsa.chilecentral.cloudapp.azure.com ./deploy/azure_crear_vm.sh subir
   ```

   El script `crear` ya abre los puertos 80 y 443 en el grupo de seguridad de red. El certificado dura 90 días y se renueva solo con `certbot.timer`. En cada actualización posterior use el mismo comando con `DOMINIO=...`; si lo omite, nginx vuelve a servir solo por `http`.

---

## 7. Cómo mostrar al docente que PostgreSQL corre dentro de la VM

### Método 1: Verificación directa por SSH (recomendado)

1. Conéctese a la máquina virtual desde su terminal local:

   ```bash
   ./deploy/azure_crear_vm.sh ssh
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

1. **Abra el puerto `5432` en Azure solo para su IP pública actual** (desde su computadora local):

   ```bash
   ./deploy/azure_crear_vm.sh abrir-postgres
   ```

   El script detecta su IP pública actual mediante `https://ifconfig.me`, crea la regla `postgres-mi-ip` en el grupo de seguridad de red `vm-labs-umsa-nsg` para el puerto `5432` restringida a `<SU_IP>/32`, e imprime el comando exacto que debe ejecutar a continuación.

2. **Reaplique la configuración en la VM autorizando únicamente esa IP:**

   ```bash
   IP_PERMITIDA=<SU_IP> ./deploy/azure_crear_vm.sh subir
   ```

   Esto ajusta `listen_addresses = '*'` en `labs-umsa.conf`, agrega la línea `hostssl labs_umsa labs_app <SU_IP>/32 scram-sha-256` en `pg_hba.conf` y habilita el puerto `5432/tcp` en `ufw` únicamente desde `<SU_IP>`.

3. **Obtenga la contraseña del usuario `labs_app` dentro de la VM:**

   ```bash
   ./deploy/azure_crear_vm.sh ssh
   sudo cat /opt/labs-umsa/.env
   ```

   En la línea `DATABASE_URL=postgresql://labs_app:<CONTRASEÑA>@localhost:5432/labs_umsa`, copie el valor de `<CONTRASEÑA>`.

4. **Configure la conexión en DBeaver (o pgAdmin):**
   - **Servidor / Host:** IP pública de la VM (consulte con `./deploy/azure_crear_vm.sh estado`).
   - **Puerto:** `5432`.
   - **Base de datos:** `labs_umsa`.
   - **Usuario:** `labs_app`.
   - **Contraseña:** la contraseña obtenida de `/opt/labs-umsa/.env`.
   - **SSL:** habilitado (por ejemplo, modo `require`), ya que `pg_hba.conf` exige `hostssl` con autenticación `scram-sha-256`.

5. **Cierre el acceso remoto al terminar la demostración:**

   Ejecute nuevamente desde su computadora local (sin `IP_PERMITIDA`):

   ```bash
   ./deploy/azure_crear_vm.sh subir
   ```

   Esto devuelve `listen_addresses` a `localhost` y retira la regla `# labs-umsa remoto` de `pg_hba.conf`. Si desea además retirar las reglas de cortafuegos del puerto `5432`:
   - En Azure (desde su computadora local):

     ```bash
     az network nsg rule delete -g rg-labs-umsa --nsg-name vm-labs-umsa-nsg -n postgres-mi-ip
     ```

   - En `ufw` (dentro de la VM): liste las reglas numeradas con `sudo ufw status numbered` y elimine la correspondiente al puerto `5432` con `sudo ufw delete <NUMERO>`.

---

## 8. Respaldos y restauración con `pg_restore`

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

## 9. Actualizar la aplicación

Cuando realice cambios en el código del proyecto en su computadora local y desee publicarlos en la VM, simplemente vuelva a ejecutar:

```bash
./deploy/azure_crear_vm.sh subir
```

El proceso es **idempotente**:

- Conserva intactos el archivo `/opt/labs-umsa/.env` (contraseña de la base y `SECRET_KEY`) y todos los datos almacenados en PostgreSQL.
- Sincroniza los archivos nuevos o modificados en `/opt/labs-umsa` con `rsync --delete` (respetando `.venv` y `.env`).
- Actualiza las dependencias de `requirements.txt` en `/opt/labs-umsa/.venv`.
- Ejecuta `scripts/init_db.py` sin borrar datos.
- Reinicia el servicio `labs-umsa`, recarga `nginx` y comprueba que `http://127.0.0.1/login` responda correctamente.

---

## 10. Apagar, encender y borrar la VM

Para no consumir horas de cómputo cuando no esté usando el sistema, administre el estado de la VM desde su computadora local:

- **Apagar la VM (desasignar):**

  ```bash
  ./deploy/azure_crear_vm.sh apagar
  ```

  Este comando ejecuta `az vm deallocate`, por lo que **no cobra cómputo** mientras la máquina permanezca apagada.

- **Encender la VM:**

  ```bash
  ./deploy/azure_crear_vm.sh encender
  ```

- **Consultar el estado y la IP pública:**

  ```bash
  ./deploy/azure_crear_vm.sh estado
  ```

- **Eliminar completamente todo el despliegue** (VM, disco, IP pública y reglas de red; solicita confirmación):

  ```bash
  ./deploy/azure_crear_vm.sh borrar
  ```

> **Nota sobre la dirección IP:** La IP pública `Standard` creada por el script en Azure es **estática**, por lo que **NO cambia al apagar y volver a encender la VM**. Siempre podrá acceder con la misma dirección `http://<IP>/`.

---

## 11. Solución de problemas

La mayoría de los diagnósticos dentro del servidor se realizan conectándose primero por SSH con `./deploy/azure_crear_vm.sh ssh`.

### 1. Error `RequestDisallowedByPolicy` o falta de capacidad al ejecutar `crear`

- Si Azure rechaza la región por política de suscripción (`RequestDisallowedByPolicy`), ejecute `crear` indicando otra región:

  ```bash
  REGION=westus2 ./deploy/azure_crear_vm.sh crear
  ```

- Si no hay capacidad para `Standard_B2ats_v2` en esa región, pruebe con `Standard_B1s`:

  ```bash
  TAMANO=Standard_B1s ./deploy/azure_crear_vm.sh crear
  ```

### 2. La aplicación no responde o `nginx` devuelve `502 Bad Gateway`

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

### 3. Errores en `nginx` o el sitio no carga en el puerto 80

Verifique la sintaxis de configuración de `nginx`, su estado y sus registros de error:

```bash
sudo nginx -t
sudo systemctl status nginx
sudo tail -n 50 /var/log/nginx/error.log
```

Si todo está correcto dentro de la VM pero no logra entrar desde su navegador:

- Confirme desde su computadora local que la VM esté en estado `VM running` y verifique su IP con `./deploy/azure_crear_vm.sh estado`.
- Asegúrese de ingresar con **`http://`** y no `https://` (la configuración inicial atiende en el puerto `80`).
- Verifique dentro de la VM que `ufw` tenga habilitado el puerto `80/tcp`:

  ```bash
  sudo ufw status verbose
  ```

### 4. DBeaver o pgAdmin no logra conectarse a PostgreSQL (puerto 5432)

- Verifique que ejecutó ambos pasos desde su computadora local: `./deploy/azure_crear_vm.sh abrir-postgres` y luego `IP_PERMITIDA=<SU_IP> ./deploy/azure_crear_vm.sh subir`.
- Confirme que su conexión en DBeaver/pgAdmin tenga **SSL habilitado** (requerido por la regla `hostssl` en `pg_hba.conf`).
- Si reinició su router o cambió de red, su IP pública pudo haber cambiado; repita `abrir-postgres` y el comando `subir` con la nueva IP.

### 5. Lentitud o falta de memoria en la instancia `Standard_B2ats_v2`

Verifique el uso de RAM y de la memoria swap de 1 GB configurada por el instalador:

```bash
free -h
swapon --show
```

### 6. Error al crear la contraseña del administrador

El script `scripts/init_db.py --admin` requiere una contraseña de **al menos 8 caracteres**. Si ingresa una más corta, el comando se cancela y deberá ejecutarlo nuevamente con una clave válida.

---

## 12. Alternativa: Google Cloud `e2-micro`

Si prefiere desplegar en **Google Cloud Platform** en lugar de Azure for Students, el script **`deploy/gcp_crear_vm.sh`** sigue disponible en el repositorio y utiliza los mismos subcomandos (`crear`, `subir`, `estado`, `encender`, `apagar`, `ssh` y `abrir-postgres`; no tiene `borrar`) junto con el mismo instalador `deploy/instalar_vm.sh`.

Tenga en cuenta que esta alternativa:

- Requiere instalar **Google Cloud CLI (`gcloud`)** e iniciar sesión con `gcloud auth login`.
- Exige configurar una **cuenta de facturación con tarjeta de débito o crédito** en Google Cloud, incluso para usar el nivel gratuito (*Always Free* `e2-micro` con disco `pd-standard` de 30 GB).
- La dirección IP externa por defecto no es estática y puede cambiar al apagar y volver a encender la VM, por lo que deberá consultar `./deploy/gcp_crear_vm.sh estado` tras encenderla.
