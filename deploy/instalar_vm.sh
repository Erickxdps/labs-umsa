#!/usr/bin/env bash
# =====================================================================
#  Instalación en la máquina virtual (Ubuntu 24.04 LTS)
#  PostgreSQL 16 + aplicación Flask (waitress) + nginx + respaldos diarios
#
#  Uso (dentro de la VM, con el proyecto ya copiado en ~/labs-umsa):
#      sudo bash ~/labs-umsa/deploy/instalar_vm.sh
#
#  Variables opcionales:
#      IP_PERMITIDA=200.87.x.x   abre PostgreSQL (5432) SOLO para esa IP (pgAdmin/DBeaver)
#      DOMINIO=midominio.com     nombre para nginx; si se indica, además obtiene un certificado
#                                HTTPS gratuito de Let's Encrypt (certbot) y redirige http -> https
#  Es idempotente: se puede volver a ejecutar para actualizar.
# =====================================================================
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Ejecute con sudo"; exit 1; }
ORIGEN="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/labs-umsa
DB=labs_umsa
DB_USER=labs_app
SERVICIO=labs-umsa
IP_PERMITIDA="${IP_PERMITIDA:-}"
DOMINIO="${DOMINIO:-_}"

paso() { echo -e "\n\033[1;34m==> $*\033[0m"; }

paso "Zona horaria de Bolivia"
timedatectl set-timezone America/La_Paz

paso "Memoria swap de 1 GB (la VM de 1 GB de RAM)"
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q /swapfile /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

paso "Paquetes del sistema"
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq postgresql postgresql-contrib python3-venv nginx rsync ufw >/dev/null
PGVER=$(ls /etc/postgresql | sort -V | tail -1)
PGCONF=/etc/postgresql/$PGVER/main

paso "Ajustes de PostgreSQL $PGVER para 1 GB de RAM"
cat > "$PGCONF/conf.d/labs-umsa.conf" <<EOF
# Generado por instalar_vm.sh
shared_buffers = 128MB
work_mem = 4MB
maintenance_work_mem = 64MB
effective_cache_size = 512MB
max_connections = 40
timezone = 'America/La_Paz'
log_timezone = 'America/La_Paz'
listen_addresses = '$( [ -n "$IP_PERMITIDA" ] && echo '*' || echo 'localhost' )'
EOF
# Acceso remoto solo desde la IP indicada, con contraseña cifrada (scram-sha-256)
sed -i '/# labs-umsa remoto/d' "$PGCONF/pg_hba.conf"
if [ -n "$IP_PERMITIDA" ]; then
  echo "hostssl $DB $DB_USER $IP_PERMITIDA/32 scram-sha-256  # labs-umsa remoto" >> "$PGCONF/pg_hba.conf"
fi
systemctl restart postgresql

paso "Usuario y base de datos"
mkdir -p "$APP"
if [ ! -f "$APP/.env" ]; then
  DB_PASS=$(openssl rand -hex 16)
  SECRET=$(openssl rand -hex 32)
  sudo -u postgres psql -qc "DO \$\$ BEGIN
      IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$DB_USER') THEN
        CREATE ROLE $DB_USER LOGIN PASSWORD '$DB_PASS';
      ELSE ALTER ROLE $DB_USER PASSWORD '$DB_PASS'; END IF; END \$\$;"
  cat > "$APP/.env" <<EOF
DATABASE_URL=postgresql://$DB_USER:$DB_PASS@localhost:5432/$DB
SECRET_KEY=$SECRET
SESSION_COOKIE_SECURE=0
EOF
  chmod 600 "$APP/.env"
  echo "Contraseña de la base generada y guardada en $APP/.env"
fi
sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname = '$DB'" | grep -q 1 \
  || sudo -u postgres createdb -O "$DB_USER" "$DB"

paso "Código de la aplicación en $APP"
id labsapp >/dev/null 2>&1 || useradd --system --home "$APP" --shell /usr/sbin/nologin labsapp
rsync -a --delete --exclude .venv --exclude .env --exclude .pgdata --exclude .git \
      --exclude investigacion --exclude __pycache__ --exclude cuentas_docentes.csv "$ORIGEN/" "$APP/"
python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -q --upgrade pip
"$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"
chown -R labsapp:labsapp "$APP"

paso "Esquema de la base (idempotente: no borra datos)"
sudo -u labsapp "$APP/.venv/bin/python" "$APP/scripts/init_db.py"

paso "Servicio systemd ($SERVICIO)"
cat > /etc/systemd/system/$SERVICIO.service <<EOF
[Unit]
Description=Control de uso de laboratorios - Informatica UMSA
After=network.target postgresql.service
Requires=postgresql.service

[Service]
User=labsapp
WorkingDirectory=$APP
ExecStart=$APP/.venv/bin/waitress-serve --listen=127.0.0.1:8000 --threads=4 --call app:create_app
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=full
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now $SERVICIO
systemctl restart $SERVICIO

paso "nginx como proxy inverso (puerto 80)"
cat > /etc/nginx/sites-available/$SERVICIO <<EOF
server {
    listen 80$([ "$DOMINIO" = "_" ] && echo " default_server");
    server_name $DOMINIO;
    client_max_body_size 2m;

    location /static/ { alias $APP/app/static/; expires 7d; }
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }
}
EOF
ln -sf /etc/nginx/sites-available/$SERVICIO /etc/nginx/sites-enabled/$SERVICIO
if [ "$DOMINIO" != "_" ]; then
  # Quien entre por la IP u otro nombre termina en el dominio
  cat > /etc/nginx/sites-available/$SERVICIO-ip <<EOF
server {
    listen 80 default_server;
    server_name _;
    return 301 https://$DOMINIO\$request_uri;
}
EOF
  ln -sf /etc/nginx/sites-available/$SERVICIO-ip /etc/nginx/sites-enabled/$SERVICIO-ip
else
  rm -f /etc/nginx/sites-enabled/$SERVICIO-ip
fi
rm -f /etc/nginx/sites-enabled/default
nginx -t -q && systemctl reload nginx

if [ "$DOMINIO" != "_" ]; then
  paso "HTTPS con Let's Encrypt para $DOMINIO"
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq certbot python3-certbot-nginx >/dev/null
  ufw allow 443/tcp >/dev/null
  # Reinstala el certificado en la configuración recién escrita (se renueva solo con certbot.timer)
  certbot --nginx -d "$DOMINIO" --non-interactive --agree-tos --register-unsafely-without-email \
          --redirect --keep-until-expiring
  # Con HTTPS, la cookie de sesión solo viaja cifrada
  sed -i 's/^SESSION_COOKIE_SECURE=.*/SESSION_COOKIE_SECURE=1/' $APP/.env
  systemctl restart $SERVICIO
fi

paso "Respaldo diario de la base (03:00, se guardan 14 días)"
install -d -o postgres -m 700 /var/backups/labs-umsa
cat > /etc/cron.d/labs-umsa-respaldo <<EOF
0 3 * * * postgres pg_dump -Fc $DB > /var/backups/labs-umsa/${DB}_\$(date +\%F).dump && find /var/backups/labs-umsa -name '*.dump' -mtime +14 -delete
EOF

paso "Cortafuegos del sistema (ufw)"
ufw allow OpenSSH >/dev/null
ufw allow 80/tcp >/dev/null
if [ -n "$IP_PERMITIDA" ]; then ufw allow from "$IP_PERMITIDA" to any port 5432 proto tcp >/dev/null; fi
ufw --force enable >/dev/null

sleep 2
if curl -fsS -o /dev/null http://127.0.0.1:8000/login; then
  echo -e "\n\033[1;32mListo.\033[0m Sistema disponible en $([ "$DOMINIO" != "_" ] && echo "https://$DOMINIO" || echo "http://$(curl -fsS --max-time 5 https://ifconfig.me 2>/dev/null || hostname -I | awk '{print $1}')")/"
else
  echo "La aplicación no respondió; revise: journalctl -u $SERVICIO -n 50"; exit 1
fi
cat <<EOF

Siguientes pasos (una sola vez):
  1) Crear el administrador:
       sudo -u labsapp $APP/.venv/bin/python $APP/scripts/init_db.py --admin admin
  2) Cargar los datos reales del SSA (con las fechas del calendario oficial):
       sudo -u labsapp $APP/.venv/bin/python $APP/scripts/cargar_reales.py \\
           --gestion "II/2026" --inicio AAAA-MM-DD --fin AAAA-MM-DD \\
           --gestion-anterior "I/2026" --inicio-anterior AAAA-MM-DD --fin-anterior AAAA-MM-DD
EOF
