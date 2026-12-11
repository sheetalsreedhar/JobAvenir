#!/bin/bash
# ----------------------------------------------------------------------------
# Start JobAvenir: double-click this file in Finder (macOS).
# A Terminal window opens, starts the app and opens it in your browser.
# Keep that window open while you use JobAvenir; close it to stop the app.
# ----------------------------------------------------------------------------

cd "$(dirname "$0")" || exit 1

# The Python that has Streamlit installed: the AAG conda environment,
# or whatever python3 is on this Mac if that environment is not there.
PYTHON="/opt/miniconda3/envs/AAG/bin/python"
if [ ! -x "$PYTHON" ]; then
    PYTHON="$(command -v python3)"
fi

# MySQL port from .streamlit/secrets.toml (MAMP: 8889, standard MySQL: 3306)
PORT=$(grep -E '^[[:space:]]*port[[:space:]]*=' .streamlit/secrets.toml 2>/dev/null | head -1 | tr -dc '0-9')
PORT=${PORT:-3306}

# If MySQL is not answering yet, open MAMP and wait up to a minute
if ! nc -z 127.0.0.1 "$PORT" 2>/dev/null; then
    echo "MySQL is not running on port $PORT yet. Opening MAMP..."
    echo "(If MAMP does not start its servers by itself, click Start in MAMP.)"
    open -a MAMP 2>/dev/null
    for i in $(seq 1 30); do
        if nc -z 127.0.0.1 "$PORT" 2>/dev/null; then
            break
        fi
        sleep 2
    done
fi

echo "Starting JobAvenir. It opens in your browser in a few seconds."
echo "Close this window to stop the app."
"$PYTHON" -m streamlit run streamlit_app.py
