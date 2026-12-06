#!/bin/sh
set -e

if [ "$#" -eq 0 ]; then
    exec alloy
fi

# Alloy v1.22 CLI commands and aliases, including Cobra's completion requests.
case "$1" in
    completion|convert|fmt|format|gql|graphql|help|otel|otel-supervisor|run|tools|validate|__complete|__completeNoDesc|-*)
        set -- alloy "$@"
        ;;
esac

exec "$@"
