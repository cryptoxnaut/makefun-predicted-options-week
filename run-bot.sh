#!/bin/sh
# Launcher for the live bot. COMMIT8 is corrected to the submitted
# commit's first 8 hex characters right after submission, before the
# bot is started; bot.py refuses to trade while it is a placeholder.
set -eu
cd "$(dirname "$0")"
export COMMIT8="${COMMIT8:-COMMIT8_PLACEHOLDER}"
export PREDICTED_CREDENTIALS="${PREDICTED_CREDENTIALS:-$HOME/.predicted/credentials-options.json}"
export BOT_STATE="${BOT_STATE:-$HOME/workspace/makefun/predicted-options-all-week-01/state/bot-state.json}"
export POLL_SEC="${POLL_SEC:-120}"
mkdir -p "$(dirname "$BOT_STATE")"
exec python3 bot.py "$@"
