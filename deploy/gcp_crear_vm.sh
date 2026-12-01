#!/usr/bin/env bash
# =====================================================================
#  Crea la VM GRATUITA en Google Cloud (nivel "Always Free") y sube el proyecto.
#  Se ejecuta desde la computadora local, con gcloud instalado y sesión iniciada.
#
#  Condiciones del nivel gratuito (para no pagar nada):
#    * tipo e2-micro, UNA sola instancia
#    * región us-central1, us-east1 o us-west1
#    * disco "pd-standard" de hasta 30 GB
#  La IP pública externa puede cobrarse aparte unos centavos por hora MIENTRAS la VM está
#  encendida: apáguela cuando no la use (./deploy/gcp_crear_vm.sh apagar).
#
#  Uso:
#    ./deploy/gcp_crear_vm.sh crear       # crea VM + reglas de firewall
#    ./deploy/gcp_crear_vm.sh subir       # copia el proyecto e instala (instalar_vm.sh)
#    ./deploy/gcp_crear_vm.sh encender | apagar | estado | ssh
# =====================================================================
set -euo pipefail
PROYECTO="${PROYECTO:-proyecto-iam-515722}"
ZONA="${ZONA:-us-central1-a}"
VM="${VM:-vm-labs-umsa}"
cd "$(dirname "$0")/.."
G="gcloud --project=$PROYECTO"

case "${1:-}" in
  crear)
    $G services enable compute.googleapis.com
    $G compute instances create "$VM" --zone="$ZONA" \
      --machine-type=e2-micro \
      --image-family=ubuntu-2404-lts-amd64 --image-project=ubuntu-os-cloud \
      --boot-disk-size=30GB --boot-disk-type=pd-standard \
      --tags=labs-web
    $G compute firewall-rules create labs-permitir-http --allow=tcp:80 \
      --target-tags=labs-web --description="Web del sistema de laboratorios" 2>/dev/null || true
    echo "VM creada. Ahora: $0 subir"
    ;;
  subir)
    tar --exclude=.venv --exclude=.pgdata --exclude=.env --exclude=.git --exclude=__pycache__ \
        --exclude=investigacion -czf /tmp/labs-umsa.tgz .
    $G compute scp /tmp/labs-umsa.tgz "$VM":~/ --zone="$ZONA"
    $G compute ssh "$VM" --zone="$ZONA" --command \
      "rm -rf ~/labs-umsa && mkdir ~/labs-umsa && tar -xzf ~/labs-umsa.tgz -C ~/labs-umsa && sudo IP_PERMITIDA='${IP_PERMITIDA:-}' bash ~/labs-umsa/deploy/instalar_vm.sh"
    ;;
  abrir-postgres)
    # Permite conectarse con pgAdmin/DBeaver SOLO desde su IP actual (útil para la defensa)
    MI_IP=$(curl -fsS https://ifconfig.me)
    $G compute firewall-rules create labs-postgres-mi-ip --allow=tcp:5432 --source-ranges="$MI_IP/32" \
      --target-tags=labs-web 2>/dev/null || \
      $G compute firewall-rules update labs-postgres-mi-ip --source-ranges="$MI_IP/32"
    echo "Ahora reinstale con: IP_PERMITIDA=$MI_IP $0 subir"
    ;;
  encender) $G compute instances start "$VM" --zone="$ZONA" ;;
  apagar)   $G compute instances stop "$VM" --zone="$ZONA" ;;
  estado)   $G compute instances describe "$VM" --zone="$ZONA" \
              --format="table(name,status,networkInterfaces[0].accessConfigs[0].natIP)" ;;
  ssh)      $G compute ssh "$VM" --zone="$ZONA" ;;
  *) sed -n '2,18p' "$0"; exit 1 ;;
esac
