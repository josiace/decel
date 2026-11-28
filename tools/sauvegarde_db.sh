#!/usr/bin/env bash
# Sauvegarde de la base PostgreSQL (Supabase, Render...) dans un fichier compressé.
#
#   export DATABASE_URL="postgresql://utilisateur:motdepasse@hote:5432/base"
#   ./tools/sauvegarde_db.sh [dossier]        # défaut : ./sauvegardes ; garde les 8 dernières (KEEP=8)
#
# Restauration (sur une base VIDE) :
#   gunzip -c sauvegardes/decel-2026-11-18-030000.sql.gz | psql "$DATABASE_URL"
# Prérequis : pg_dump (paquet postgresql-client). Ne jamais mettre DATABASE_URL dans un fichier versionné.
set -euo pipefail
: "${DATABASE_URL:?Définis DATABASE_URL avant de lancer le script.}"
DEST="${1:-./sauvegardes}"
KEEP="${KEEP:-8}"
mkdir -p "$DEST"
FILE="$DEST/decel-$(date +%Y-%m-%d-%H%M%S).sql.gz"
trap 'rm -f "$FILE.tmp"' EXIT

pg_dump --no-owner --no-privileges "$DATABASE_URL" | gzip -9 > "$FILE.tmp"
gzip -t "$FILE.tmp"                                   # le fichier compressé est-il lisible ?
[ "$(wc -c < "$FILE.tmp")" -gt 200 ] || { echo "Sauvegarde suspecte (trop petite), abandon." >&2; exit 1; }
mv "$FILE.tmp" "$FILE"
# rotation : on ne garde que les $KEEP plus récentes
ls -1t "$DEST"/decel-*.sql.gz | tail -n +$((KEEP + 1)) | xargs -r rm -f
echo "OK : $FILE ($(du -h "$FILE" | cut -f1))"
