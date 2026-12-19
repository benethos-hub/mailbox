#!/bin/sh
# Removes the demo with the connector: its containers, volumes and
# networks, secrets/ and .env, and the images MAILBOX_DEMO_SERVICE=local
# built for it. The images of a release it pulled stay, as any other
# image on this host.
#
#   sh containers/demo/mailbox-service-with-mcp-connector/down.sh

set -eu
export MSYS_NO_PATHCONV=1

say() { printf 'down: %s\n' "$1" >&2; }

cd "$(dirname "$0")"
if [ -e .env ]; then
    say "the containers, volumes and networks of mailbox-demo-connector"
    docker compose --profile tools down --volumes --remove-orphans \
        >/dev/null 2>&1 || true
else
    # Without .env compose cannot read the file: by the project's label.
    say "the containers, volumes and networks of mailbox-demo-connector, by label"
    filter="label=com.docker.compose.project=mailbox-demo-connector"
    ids=$(docker ps -aq --filter "$filter")
    # shellcheck disable=SC2086
    [ -z "$ids" ] || docker rm -f $ids >/dev/null
    for volume in $(docker volume ls -q --filter "$filter"); do
        docker volume rm "$volume" >/dev/null
    done
    for network in $(docker network ls -q --filter "$filter"); do
        docker network rm "$network" >/dev/null
    done
fi
for image in benethos-mailbox-service:demo-connector benethos-mailbox-mcp:demo-connector; do
    docker image rm "$image" >/dev/null 2>&1 && say "removed $image" || true
done
rm -rf secrets .env
say "done"
