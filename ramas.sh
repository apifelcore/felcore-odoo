#!/usr/bin/env bash
# Actualiza las ramas 16.0 a 20.0 (las que lee Odoo Apps) desde src/. No toca la rama actual ni publica nada.
set -euo pipefail
cd "$(dirname "$0")"
# Las ramas son públicas: sin el correo personal.
export GIT_AUTHOR_NAME="FELCORE SOLUTIONS" GIT_COMMITTER_NAME="FELCORE SOLUTIONS"
export GIT_AUTHOR_EMAIL=370853838+apifelcore@users.noreply.github.com GIT_COMMITTER_EMAIL=370853838+apifelcore@users.noreply.github.com
mensaje=${1:-Update from main $(git rev-parse --short HEAD)}
for v in 16 17 18 19 20; do
    tmp=$(mktemp -d)
    python3 build.py "$v" "$tmp/m"
    export GIT_INDEX_FILE="$tmp/indice"
    git --work-tree="$tmp/m" add -A .
    arbol=$(git write-tree)
    unset GIT_INDEX_FILE
    rama="refs/heads/$v.0"
    if padre=$(git rev-parse -q --verify "$rama"); then
        [ "$(git rev-parse "$padre^{tree}")" = "$arbol" ] || git update-ref "$rama" "$(git commit-tree "$arbol" -p "$padre" -m "$mensaje")"
    else
        git update-ref "$rama" "$(git commit-tree "$arbol" -m "$mensaje")"
    fi
    rm -rf "$tmp"
    echo "$v.0 $(git rev-parse --short "$rama")"
done
