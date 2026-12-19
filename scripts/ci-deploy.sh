#!/bin/sh
# The forced command of the GitHub Actions key in the server's authorized_keys: whatever the
# client asks to run arrives as SSH_ORIGINAL_COMMAND, and the only thing this key can do is
# deploy the commit it names. The deploy user is in the docker group, so a full shell on this
# key would be root on the server for anyone holding the secret.
set -eu

sha=${SSH_ORIGINAL_COMMAND:-}
# Hex only, so the value is safe to hand to make, which pastes it into a shell command.
case $sha in
    *[!0-9a-f]*) sha= ;;
esac
if [ ${#sha} -ne 40 ]; then
    echo "expected a full commit SHA" >&2
    exit 2
fi

cd "$(dirname "$0")/.."
exec make deploy APP_ENV=prod REF="$sha"
