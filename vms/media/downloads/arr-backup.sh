#!/bin/sh
# The nightly dump of one *arr (Radarr, Sonarr, Lidarr, Prowlarr), run inside its container by
# the host (backup_dumps of the media VM, ansible/group_vars/all/vms.yml):
#
#   docker exec -u abc downloads-radarr-1 sh /usr/local/bin/arr-backup 7878 v3
#
# Asks the app for a backup (its configuration and a consistent copy of its SQLite database, in
# one zip), writes the zip on standard output, then deletes it. Restore: upload the zip in the
# app (System, Backup, Restore). Run as the app's user (abc): root has no capabilities in these
# containers, so it may not delete the app's files. Arguments: the app's port and its API
# version (v3 for Radarr and Sonarr, v1 for Lidarr and Prowlarr).
set -eu

port=$1
version=$2
api="http://localhost:$port/api/$version"

# The API key: from the environment when the stack sets it (<APP>__AUTH__APIKEY), else from
# config.xml.
key=$(env | sed -n 's/^[A-Z]*__AUTH__APIKEY=//p' | head -n 1)
if [ -z "$key" ]; then
    key=$(sed -n 's:.*<ApiKey>\(.*\)</ApiKey>.*:\1:p' /config/config.xml)
fi

call() {
    curl -fsS --max-time 30 -H "X-Api-Key: $key" "$@"
}

id=$(call -H 'Content-Type: application/json' -d '{"name":"Backup"}' "$api/command" \
    | grep -o '"id": *[0-9]*' | tail -n 1 | grep -o '[0-9]*$')

# Wait for the command (seconds on these databases), at most 10 minutes.
i=0
while :; do
    status=$(call "$api/command/$id" | grep -o '"status": *"[a-z]*"' | head -n 1 | sed 's/.*"\([a-z]*\)"$/\1/')
    case $status in
        completed) break ;;
        queued | started) ;;
        *) echo "arr-backup: backup command $id: $status" >&2; exit 1 ;;
    esac
    i=$((i + 1))
    if [ "$i" -ge 300 ]; then
        echo "arr-backup: backup command $id still $status after 10 minutes" >&2
        exit 1
    fi
    sleep 2
done

zip=$(ls -1t /config/Backups/manual/*.zip | head -n 1)
trap 'rm -f "$zip"' EXIT
cat "$zip"
