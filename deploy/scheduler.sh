#!/usr/bin/env bash
# Your own free post scheduler (Postiz) on this PC, in one command.   deploy/scheduler.sh [start|stop|status|close]
#   start   makes ~/postiz with its own random passwords (once), starts it and waits until it answers on http://localhost:4007
#   close   after you made your account: nobody else can sign up
#   stop    stops it; your accounts and posts are kept
set -euo pipefail
VERSION="${POSTIZ_VERSION:-v2.9.0}"
DIR="${POSTIZ_DIR:-$HOME/postiz}"
HERE="$(cd "$(dirname "$0")" && pwd)"
export DOCKER_CONTEXT="${DOCKER_CONTEXT:-default}"
docker info >/dev/null 2>&1 || { echo "Docker is not running. Start it, then run this again."; exit 4; }
case "${1:-start}" in
  start)
    if [[ -e "$DIR" && ! -f "$DIR/.studio-scheduler" ]]; then echo "$DIR is already there and was not made by this script. Nothing was changed. Set POSTIZ_DIR to another folder."; exit 2; fi
    mkdir -p "$DIR"; umask 077; touch "$DIR/.studio-scheduler"
    cp "$HERE/scheduler-compose.yml" "$DIR/docker-compose.yml"
    if [[ ! -f "$DIR/.env" ]]; then
      printf 'POSTIZ_VERSION=%s\nJWT_SECRET=%s\nDB_PASSWORD=%s\nDISABLE_REGISTRATION=false\n' "$VERSION" "$(openssl rand -hex 32)" "$(openssl rand -hex 24)" > "$DIR/.env"
    fi
    if [[ ! -f "$DIR/accounts.env" ]]; then
      cat > "$DIR/accounts.env" <<'KEYS'
# The keys of your own free developer apps. Fill in the ones you use, then run deploy/scheduler.sh again. Each platform's steps: docs.postiz.com/providers
YOUTUBE_CLIENT_ID=
YOUTUBE_CLIENT_SECRET=
FACEBOOK_APP_ID=
FACEBOOK_APP_SECRET=
TIKTOK_CLIENT_ID=
TIKTOK_CLIENT_SECRET=
LINKEDIN_CLIENT_ID=
LINKEDIN_CLIENT_SECRET=
KEYS
    fi
    cd "$DIR"; echo "Starting the scheduler. The first time downloads a few gigabytes."
    docker compose up -d
    for _ in $(seq 1 90); do
      if curl -fs -o /dev/null --max-time 5 http://localhost:4007/auth; then echo "Ready: open http://localhost:4007 and make your account, then run: deploy/scheduler.sh close"; exit 0; fi
      sleep 4
    done
    echo "It has not answered after 6 minutes. See what it says: cd $DIR && docker compose logs --tail 40 postiz"; exit 1 ;;
  close) cd "$DIR"; sed -i 's/^DISABLE_REGISTRATION=.*/DISABLE_REGISTRATION=true/' .env; docker compose up -d postiz; echo "Sign-up is closed." ;;
  stop) cd "$DIR"; docker compose stop ;;
  status) cd "$DIR"; docker compose ps ;;
  *) sed -n 2,5p "$0"; exit 2 ;;
esac
