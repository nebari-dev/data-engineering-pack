{{- define "nebari-data-engineering-pack.postgresql.start" -}}
# Map the subchart database setting to the Docker Official image.
export POSTGRES_DB="${POSTGRES_DB:-${POSTGRES_DATABASE:-postgres}}"
# Preserve the separate application login when configured.
source /usr/local/bin/docker-entrypoint.sh
if [ "${POSTGRES_USER:-postgres}" != postgres ]; then
  file_env POSTGRES_PASSWORD
  file_env POSTGRES_POSTGRES_PASSWORD
  export POSTGRES_APP_USER="$POSTGRES_USER" POSTGRES_APP_PASSWORD="$POSTGRES_PASSWORD"
  export POSTGRES_USER=postgres POSTGRES_PASSWORD="$POSTGRES_POSTGRES_PASSWORD"
fi
exec docker-entrypoint.sh postgres
{{- end -}}

{{- define "nebari-data-engineering-pack.postgresql.applicationRole" -}}
\getenv app_user POSTGRES_APP_USER
\getenv app_password POSTGRES_APP_PASSWORD
\getenv app_database POSTGRES_DB
\if :{?app_user}
CREATE ROLE :"app_user" LOGIN PASSWORD :'app_password';
ALTER DATABASE :"app_database" OWNER TO :"app_user";
\endif
{{- end -}}
