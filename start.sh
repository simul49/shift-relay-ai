#!/bin/sh
# Start the local workstation from any directory. No global package installation.
set -eu
cd "$(dirname "$0")"

voice=false
broker=false
temporary=false
setup=false
for argument in "$@"; do
  case "$argument" in
    --voice) voice=true; export RELAY_VOICE=true ;;
    --mqtt) broker=true ;;
    --fresh)
      temporary=true
      export RELAY_DEMO=true RELAY_DATABASE_URL=sqlite://
      export RELAY_MQTT_HOST='' RELAY_OLLAMA_MODEL=''
      echo 'Temporary demo. Changes disappear when this process stops.'
      ;;
    --setup) setup=true ;;
    -h|--help)
      printf '%s\n' 'Usage: ./start.sh [--voice] [--mqtt] [--fresh] [--setup]' \
        '  --mqtt    Run the authenticated local broker using Docker Compose.' \
        '  --voice   Install local Whisper support and cache the configured model.' \
        '  --fresh   Start a separate in-memory demo, leaving any saved data alone.' \
        '  --setup   Reinstall web dependencies, rebuild the UI and sync Python.' \
        'Set APP_PORT to override the default port 8210.'
      exit 0
      ;;
    *) printf 'Unknown option: %s\n' "$argument" >&2; exit 2 ;;
  esac
done

if [ ! -x .venv/bin/uvicorn ] || [ uv.lock -nt .venv/.relay-ready ] || [ "$setup" = true ] ||
   { [ "$voice" = true ] && ! .venv/bin/python -c 'import faster_whisper' 2>/dev/null; }; then
  command -v uv >/dev/null || { echo 'Install uv first: https://docs.astral.sh/uv/' >&2; exit 1; }
  if [ "$voice" = true ]; then
    uv sync --frozen --python 3.12 --extra voice
  else
    uv sync --frozen --python 3.12 --inexact
  fi
  touch .venv/.relay-ready
fi
if [ "$voice" = true ]; then
  .venv/bin/python -m scripts.download_voice
fi
if [ "$broker" = true ] && [ "$temporary" = false ]; then
  .venv/bin/python scripts/configure.py
  docker compose -p shiftrelaynative -f compose.yaml -f deploy/native.yaml up -d --wait mqtt
  export RELAY_MQTT_HOST=127.0.0.1 RELAY_MQTT_PORT="${MQTT_PORT:-18883}"
  export RELAY_MQTT_USERNAME=reader RELAY_MQTT_PASSWORD_FILE=.secrets/mqtt_reader_password
fi
if [ ! -x web/node_modules/.bin/vite ] || [ web/package-lock.json -nt web/node_modules/.relay-ready ] || [ "$setup" = true ]; then
  command -v npm >/dev/null || { echo 'Install Node.js 22+ and npm first.' >&2; exit 1; }
  (cd web && npm ci --no-audit --no-fund)
  touch web/node_modules/.relay-ready
  setup=true
fi
if [ ! -f web/dist/index.html ] || [ "$setup" = true ] ||
   [ -n "$(find web/src web/public web/index.html web/vite.config.js web/tsconfig.json shiftrelay/hazards.json -newer web/dist/index.html -print -quit)" ]; then
  (cd web && npm run build)
fi

echo "Open http://127.0.0.1:${APP_PORT:-8210} and press Ctrl+C here to stop."
exec .venv/bin/python -m uvicorn shiftrelay.main:app --host 127.0.0.1 --port "${APP_PORT:-8210}" --no-access-log
