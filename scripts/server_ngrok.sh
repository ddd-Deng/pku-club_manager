#!/usr/bin/env bash
# Publish the course website on the account's assigned HTTPS domain.
set -eu
umask 077
cd "$HOME/campus-club-web/ngrok"
exec 9>website-tunnel.lock
flock -n 9 || { echo 'Website tunnel is already running.' >&2; exit 1; }
printf 'version: "3"\nagent:\n  web_addr: false\n' > website-agent.yml
exec ./ngrok http http://127.0.0.1:18087 \
  --config "$HOME/.config/ngrok/ngrok.yml" --config website-agent.yml \
  --inspect=false --log=stdout --log-format=json
