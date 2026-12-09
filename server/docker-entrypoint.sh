#!/bin/bash
set -euo pipefail

sync_dir="${PYTHONPATH:-/opt/mc-sync:/opt/mc-sync/vendor}"
PYTHONPATH="${sync_dir}" python3 -m sync_mods
PYTHONPATH="${sync_dir}" python3 -m sync_mod_configurations
PYTHONPATH="${sync_dir}" python3 -m sync_datapacks
exec /start "$@"
