#!/usr/bin/env bash
set -euo pipefail
: "${GITHUB_RUN_ID:?Use a fresh GitHub-hosted runner}"
: "${GITHUB_RUN_ATTEMPT:?GitHub run attempt required}"
: "${RUNNER_TEMP:?GitHub runner temp directory required}"
: "${ACCEPTANCE_OUTPUT:?Acceptance output directory required}"
export COMPOSE_PROJECT_NAME="nepse-accept-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
export ACCEPTANCE_VOLUME="${COMPOSE_PROJECT_NAME}-data"
unset DOCKER_HOST DOCKER_CONTEXT
docker context use default
mkdir -p "$ACCEPTANCE_OUTPUT"
override="$(mktemp "$RUNNER_TEMP/nepse-compose.XXXXXX.yaml")"
cat > "$override" <<'YAML'
services:
  nepse-api:
    image: ${COMPOSE_PROJECT_NAME}:local
volumes:
  nepse-data:
    name: ${ACCEPTANCE_VOLUME}
YAML
export COMPOSE_FILE="$PWD/compose.yaml:$override"
if docker volume inspect "$ACCEPTANCE_VOLUME" >/dev/null 2>&1; then
  echo "Refusing existing volume"; exit 1
fi
if [ -n "$(docker ps -aq --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME")" ]; then
  echo "Refusing existing container"; exit 1
fi
cleanup() {
  local rc=$?
  trap - EXIT
  set +e
  docker compose logs --no-color > "$ACCEPTANCE_OUTPUT/container.log" 2>&1
  docker compose down --volumes --remove-orphans > "$ACCEPTANCE_OUTPUT/cleanup.log" 2>&1
  local down_status=$?
  local volume_count container_count network_count
  volume_count=$(docker volume ls -q --filter "name=^${ACCEPTANCE_VOLUME}$")
  container_count=$(docker ps -aq --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME")
  network_count=$(docker network ls -q --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME")
  if [ "$down_status" -ne 0 ] || [ -n "$volume_count$container_count$network_count" ]; then
    echo "cleanup not verified" >> "$ACCEPTANCE_OUTPUT/cleanup.log"
    rc=1
  else
    echo "disposable containers, networks and volume absent" >> "$ACCEPTANCE_OUTPUT/cleanup.log"
  fi
  (cd "$ACCEPTANCE_OUTPUT" && find . -maxdepth 1 -type f ! -name SHA256SUMS.txt -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS.txt)
  exit "$rc"
}
trap cleanup EXIT
{
  git rev-parse HEAD
  uname -a
  docker version
  docker compose version
  printf 'project=%s\nvolume=%s\n' "$COMPOSE_PROJECT_NAME" "$ACCEPTANCE_VOLUME"
} > "$ACCEPTANCE_OUTPUT/environment.txt"
docker compose config --quiet
docker compose up --build --detach
before_id=$(docker compose ps -q nepse-api)
docker inspect "$before_id" --format '{{json .Mounts}}' > "$ACCEPTANCE_OUTPUT/before-mounts.json"
docker inspect "$before_id" --format '{{.Image}}' > "$ACCEPTANCE_OUTPUT/image-id.txt"
python scripts/verify_docker_persistence.py > "$ACCEPTANCE_OUTPUT/restart.json"
test "$before_id" = "$(docker compose ps -q nepse-api)"
docker compose up --detach --force-recreate --no-build nepse-api
after_id=$(docker compose ps -q nepse-api)
test -n "$after_id"
test "$before_id" != "$after_id"
docker inspect "$after_id" --format '{{json .Mounts}}' > "$ACCEPTANCE_OUTPUT/after-mounts.json"
BEFORE_ID="$before_id" AFTER_ID="$after_id" python - <<'PY'
import importlib.util
import json
import os
from pathlib import Path

out = Path(os.environ["ACCEPTANCE_OUTPUT"])
restart = json.loads((out / "restart.json").read_text())
spec = importlib.util.spec_from_file_location("original_drill", "scripts/verify_docker_persistence.py")
drill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drill)
drill.SYMBOL = restart["symbol"]
drill.wait_healthy()
restored = drill.get_expected_row()
assert restored == restart["row_before_restart"] == restart["row_after_restart"]
volume = os.environ["ACCEPTANCE_VOLUME"]
for file in ("before-mounts.json", "after-mounts.json"):
    mounts = json.loads((out / file).read_text())
    assert any(m["Type"] == "volume" and m["Name"] == volume and m["Destination"] == "/var/lib/nepse" for m in mounts), mounts
restart.update(row_after_recreate=restored, status="restart_and_recreate_persistence_passed",
               volume=volume, before_container=os.environ["BEFORE_ID"], after_container=os.environ["AFTER_ID"],
               note="Synthetic API DuckDB only on GitHub-hosted runner. No target-host or bronze-store certification.")
(out / "persistence.json").write_text(json.dumps(restart, indent=2, sort_keys=True) + "\n")
print(json.dumps(restart, indent=2, sort_keys=True))
PY
