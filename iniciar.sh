#!/usr/bin/env bash
# Arranca PostgreSQL local (si se usa el clúster del proyecto) y la aplicación.
cd "$(dirname "$0")"
PG=/usr/lib/postgresql/16/bin
if [ -d .pgdata ] && ! "$PG/pg_ctl" -D .pgdata status >/dev/null 2>&1; then
  "$PG/pg_ctl" -D .pgdata -l .pgdata/log.txt start >/dev/null && echo "PostgreSQL local iniciado (puerto 5433)"
fi
PUERTO="${PUERTO:-5080}"
echo "Sistema en http://127.0.0.1:$PUERTO  (Ctrl+C para detener)"
( sleep 2; xdg-open "http://127.0.0.1:$PUERTO" >/dev/null 2>&1 ) &
exec .venv/bin/waitress-serve --listen="127.0.0.1:$PUERTO" --call app:create_app
