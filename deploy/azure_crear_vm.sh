#!/usr/bin/env bash
# =====================================================================
#  Crea la VM en Azure for Students y sube el proyecto.
#  Se ejecuta desde la computadora local, con Azure CLI (az) y sesión iniciada:
#      az login          (con la cuenta donde se activó Azure for Students)
#
#  Para no gastar el crédito (los 100 USD de Azure for Students no piden tarjeta):
#    * tamaño Standard_B2ats_v2 (2 vCPU AMD, 1 GB RAM; B1s no está habilitada en chilecentral): 750 h/mes incluidas en los servicios gratuitos
#    * disco del sistema Premium SSD de 64 GB (P6): incluido en los servicios gratuitos
#    * IP pública Standard estática: se cobra unos centavos del crédito, NO cambia al apagar
#  Apague la VM con "apagar" (desasigna): una VM solo detenida desde Linux sigue cobrando.
#
#  Uso:
#    ./deploy/azure_crear_vm.sh crear            # grupo de recursos + VM + puerto 80
#    ./deploy/azure_crear_vm.sh subir            # copia el proyecto e instala (instalar_vm.sh)
#    ./deploy/azure_crear_vm.sh abrir-postgres   # abre 5432 solo para su IP (pgAdmin/DBeaver)
#    ./deploy/azure_crear_vm.sh dominio          # nombre gratis labs-umsa.<region>.cloudapp.azure.com
#    DOMINIO=labs-umsa.chilecentral.cloudapp.azure.com ./deploy/azure_crear_vm.sh subir   # + HTTPS
#    ./deploy/azure_crear_vm.sh encender | apagar | estado | ssh | borrar
#
#  Variables opcionales: REGION (chilecentral), GRUPO (rg-labs-umsa), VM (vm-labs-umsa),
#  TAMANO (Standard_B2ats_v2). Si la región no está permitida en su suscripción, pruebe otra:
#      REGION=westus2 ./deploy/azure_crear_vm.sh crear
# =====================================================================
set -euo pipefail
REGION="${REGION:-chilecentral}"
GRUPO="${GRUPO:-rg-labs-umsa}"
VM="${VM:-vm-labs-umsa}"
TAMANO="${TAMANO:-Standard_B2ats_v2}"
USUARIO=azureuser
cd "$(dirname "$0")/.."

ip_vm() { az vm show -d -g "$GRUPO" -n "$VM" --query publicIps -o tsv; }
SSH_OPTS="-o StrictHostKeyChecking=accept-new"

case "${1:-}" in
  dominio)
    # Nombre gratuito <ETIQUETA>.<region>.cloudapp.azure.com para la IP pública
    az network public-ip update -g "$GRUPO" -n "${VM}PublicIP" --dns-name "${ETIQUETA:-labs-umsa}" \
      --query dnsSettings.fqdn -o tsv
    echo "Para HTTPS: DOMINIO=<ese nombre> $0 subir"
    ;;
  crear)
    az group create -n "$GRUPO" -l "$REGION" -o none
    az vm create -g "$GRUPO" -n "$VM" -l "$REGION" \
      --image Ubuntu2404 --size "$TAMANO" \
      --admin-username "$USUARIO" --generate-ssh-keys \
      --storage-sku Premium_LRS --os-disk-size-gb 64 \
      --public-ip-sku Standard --nsg "${VM}-nsg" -o table
    az vm open-port -g "$GRUPO" -n "$VM" --port 80 --priority 900 -o none
    az vm open-port -g "$GRUPO" -n "$VM" --port 443 --priority 905 -o none
    echo "VM creada en http://$(ip_vm)/ (aún vacía). Ahora: $0 subir"
    ;;
  subir)
    IP=$(ip_vm)
    tar --exclude=.venv --exclude=.pgdata --exclude=.env --exclude=.git --exclude=__pycache__ \
        --exclude=investigacion --exclude=cuentas_docentes.csv -czf /tmp/labs-umsa.tgz .
    scp $SSH_OPTS /tmp/labs-umsa.tgz "$USUARIO@$IP":~/
    ssh $SSH_OPTS "$USUARIO@$IP" \
      "rm -rf ~/labs-umsa && mkdir ~/labs-umsa && tar -xzf ~/labs-umsa.tgz -C ~/labs-umsa && sudo IP_PERMITIDA='${IP_PERMITIDA:-}' DOMINIO='${DOMINIO:-}' bash ~/labs-umsa/deploy/instalar_vm.sh"
    echo "Listo: ${DOMINIO:+https://$DOMINIO/ y }http://$IP/"
    ;;
  abrir-postgres)
    MI_IP=$(curl -fsS https://ifconfig.me)
    az network nsg rule create -g "$GRUPO" --nsg-name "${VM}-nsg" -n postgres-mi-ip \
      --priority 910 --access Allow --protocol Tcp --destination-port-ranges 5432 \
      --source-address-prefixes "$MI_IP/32" -o none
    echo "Puerto 5432 abierto solo para $MI_IP. Ahora reinstale con: IP_PERMITIDA=$MI_IP $0 subir"
    ;;
  encender) az vm start -g "$GRUPO" -n "$VM" && echo "http://$(ip_vm)/" ;;
  apagar)   az vm deallocate -g "$GRUPO" -n "$VM" ;;
  estado)   az vm show -d -g "$GRUPO" -n "$VM" --query "{vm:name, estado:powerState, ip:publicIps}" -o table ;;
  ssh)      ssh $SSH_OPTS "$USUARIO@$(ip_vm)" ;;
  borrar)   az group delete -n "$GRUPO" ;;   # elimina TODO (VM, disco, IP); pide confirmación
  *) sed -n '2,24p' "$0"; exit 1 ;;
esac
