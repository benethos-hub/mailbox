#!/bin/sh
# Removes the test mail server: the containers, volumes and network of the
# compose project mailbox-test-mail-server, found by its label, so it works on a
# folder whose secrets/ are gone too. What it leaves: secrets/ beside it,
# the admin and account passwords and the test CA, so the next
# setup.sh gives the same accounts and a client that trusts the CA keeps
# trusting it. And every image on this host.
#
#   sh containers/test-mail-server/down.sh
set -eu
export MSYS_NO_PATHCONV=1

say() { printf '%s\n' "$*"; }

command -v docker >/dev/null || { say "down: docker is missing"; exit 1; }

filter="label=com.docker.compose.project=mailbox-test-mail-server"
ids=$(docker ps -aq --filter "$filter")
volumes=$(docker volume ls -q --filter "$filter")
networks=$(docker network ls -q --filter "$filter")
if [ -z "$ids$volumes$networks" ]; then
    say "down: nothing of mailbox-test-mail-server is there"
    exit 0
fi
say "down: the containers, volumes and network of mailbox-test-mail-server"
# shellcheck disable=SC2086
[ -z "$ids" ] || docker rm -f $ids >/dev/null
for volume in $volumes; do
    docker volume rm "$volume" >/dev/null
done
for network in $networks; do
    docker network rm "$network" >/dev/null
done
say "down: done, secrets/ kept"
