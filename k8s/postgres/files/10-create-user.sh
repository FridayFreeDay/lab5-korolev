#!/usr/bin/env bash
# Роль program создаётся с паролем из Secret (а не захардкоженным 'test', как в docker compose).
# Том с init-скриптами смонтирован с defaultMode 0555, поэтому entrypoint запускает файл как программу.
set -euo pipefail
psql -v ON_ERROR_STOP=1 -v pwd="$PROGRAM_PASSWORD" \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE program WITH LOGIN PASSWORD :'pwd';
SQL
