#!/bin/sh
# Git HTTPS credentials are read from the ephemeral BuildKit secret only.
case "$1" in
  *Username*github.com*) printf '%s\n' x-access-token ;;
  *Password*github.com*) cat /run/secrets/GIT_AUTH_TOKEN ;;
  *) exit 1 ;;
esac
