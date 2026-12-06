#!/bin/sh
set -eu

image=${1:?Usage: smoke-test.sh IMAGE}

alloy_status=0
alloy_output=$(docker run --rm --network none --entrypoint /bin/alloy "$image" 2>&1) || alloy_status=$?
wrapper_status=0
wrapper_output=$(docker run --rm --network none --entrypoint /usr/local/bin/docker-entrypoint.sh "$image" 2>&1) || wrapper_status=$?
if [ "$wrapper_status" -ne "$alloy_status" ] || [ "$wrapper_output" != "$alloy_output" ]; then
    printf 'Zero-argument entrypoint mismatch\nDirect Alloy (%s): %s\nWrapper (%s): %s\n' \
        "$alloy_status" "$alloy_output" "$wrapper_status" "$wrapper_output" >&2
    exit 1
fi

docker run --rm --network none "$image" --version
docker run --rm --network none "$image" alloy --version

help=$(docker run --rm --network none "$image" --help)
commands=$(printf '%s\n' "$help" | awk '/^Available Commands:$/ { found = 1; next } found && !NF { exit } found { print $1 }')
test -n "$commands"
printf '%s\n' "$commands" | while IFS= read -r command; do
    docker run --rm --network none "$image" "$command" --help >/dev/null
done

docker run --rm --network none "$image" format --help >/dev/null
docker run --rm --network none "$image" graphql --help >/dev/null
docker run --rm --network none "$image" __complete '' >/dev/null
docker run --rm --network none "$image" __completeNoDesc '' >/dev/null
docker run --rm --network none "$image" validate /etc/alloy/config.alloy
docker run --rm --network none "$image" sh -c 'test "$1" = "two words"' sh 'two words'
docker run --rm --network none "$image" bash -c '[[ -n $BASH_VERSION ]]'
docker run --rm --network none --entrypoint /bin/otelcol "$image" --help
docker run --rm --network none --entrypoint /bin/otel-supervisor "$image" --help
docker run --rm --network none --user 473:473 --entrypoint /bin/sh "$image" \
    -c 'test -w /var/lib/alloy/supervisor'

container=$(docker run --detach --network none "$image")
trap 'docker rm -fv "$container" >/dev/null' EXIT

for _ in $(seq 1 30); do
    if docker exec "$container" wget -T 2 -q -O /dev/null http://127.0.0.1:12345/-/ready; then
        echo 'Alloy started with its default configuration.'
        exit 0
    fi
    if [ "$(docker inspect --format '{{.State.Running}}' "$container")" != true ]; then
        break
    fi
    sleep 1
done

echo 'Alloy did not become ready with its default configuration.' >&2
docker logs "$container" >&2
exit 1
