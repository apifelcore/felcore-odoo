#!/usr/bin/env bash
# Pruebas en contenedores: ./probar.sh <versión> [módulos] | ./probar.sh limpiar <versión>
# La primera corrida instala las dependencias en una base plantilla; las siguientes la copian y tardan segundos.
set -euo pipefail
cd "$(dirname "$0")"
if [ "$1" = limpiar ]; then
    docker rm -f "felcore-odoo-$2-db" >/dev/null 2>&1 || true
    docker volume rm "felcore-odoo-$2-data" >/dev/null 2>&1 || true
    docker network rm "felcore-odoo-$2" >/dev/null 2>&1 || true
    exit
fi
v=$1; modulos=${2:-$(ls src | paste -sd,)}
red="felcore-odoo-$v"; db="$red-db"
deps=account,portal,sale_management,sale_stock,website_sale,point_of_sale
python3 build.py "$v" "dist/$v"
odoo() {
    docker run --rm --network "$red" -v "$red-data:/var/lib/odoo" -v "$PWD/dist/$v:/mnt/extra-addons:ro" "odoo:$v" \
        odoo --db_host=db --stop-after-init --log-level="${NIVEL:-warn}" "$@"
}
if ! docker inspect "$db" >/dev/null 2>&1; then
    docker network create "$red" >/dev/null
    docker run -d --name "$db" --network "$red" --network-alias db --tmpfs /var/lib/postgresql/data \
        -e POSTGRES_USER=odoo -e POSTGRES_PASSWORD=odoo -e POSTGRES_DB=postgres postgres:16 -c fsync=off -c max_connections=200 >/dev/null
fi
until docker exec "$db" pg_isready -q -h 127.0.0.1 -U odoo; do sleep 0.5; done
en_datos() { docker run --rm -u root --entrypoint bash -v "$red-data:/d" "odoo:$v" -c "cd /d/filestore && $1"; }
sql() { docker exec "$db" psql -qtA -U odoo -d postgres -c "$1"; }
if [ -z "$(sql "SELECT 1 FROM pg_database WHERE datname='plantilla'")" ]; then
    odoo -d instalando -i "$deps" --without-demo=True
    sql "ALTER DATABASE instalando RENAME TO plantilla"
fi
prueba="prueba_$$"
partes=(${ETIQUETAS:-$(echo "/$modulos" | sed 's#,# /#g; s#/felcore_fel\b\([^_]\|$\)#/felcore_fel:TestFel /felcore_fel:TestPaginas\1#')})
borrar() { for b in "$prueba" $(seq -f "${prueba}_%g" 0 $((${#partes[@]} - 1))); do sql "DROP DATABASE IF EXISTS $b WITH (FORCE)"; done; en_datos "rm -rf ${prueba}*"; }
trap borrar EXIT
sql "CREATE DATABASE $prueba TEMPLATE plantilla"
odoo -d "$prueba" -i "$modulos" --without-demo=True 2>&1 | tee "dist/$v.log"
# Cada módulo se prueba en su propia copia de la base, en paralelo.
for i in "${!partes[@]}"; do sql "CREATE DATABASE ${prueba}_$i TEMPLATE $prueba"; done
en_datos "for b in $(seq -s' ' -f "${prueba}_%g" 0 $((${#partes[@]} - 1))); do cp -r instalando \$b; cp -r $prueba/. \$b/ 2>/dev/null; chown -R odoo: \$b; done"
for i in "${!partes[@]}"; do
    NIVEL=info odoo -d "${prueba}_$i" --test-tags "${partes[$i]}" >"dist/$v-$i.log" 2>&1 &
done
wait
cat dist/$v-[0-9]*.log >>"dist/$v.log"; rm -f dist/$v-[0-9]*.log
grep -E ' (WARNING|ERROR|CRITICAL) |^(Traceback|  File "/mnt|[A-Za-z.]*(Error|Exception))|tests? in|failed' "dist/$v.log" || true
! grep -qE ' (ERROR|CRITICAL) ' "dist/$v.log"
