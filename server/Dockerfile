FROM python:3.12-slim AS py-deps

COPY --from=ghcr.io/astral-sh/uv:0.6 /uv /usr/local/bin/uv
WORKDIR /tmp/server-deps
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt && \
    pip install --no-cache-dir --only-binary=:all: --target /opt/mc-sync/vendor -r requirements.txt && \
    find /opt/mc-sync/vendor -name "__pycache__" -type d -prune -exec rm -rf {} +

FROM itzg/minecraft-server:latest

# Default ALLOW_FLIGHT=true to prevent vanilla anti-fly false positives on deep falls
# and modded movement (overridable via docker-compose.yml / environment).
ENV MC_DATA_DIR=/data \
    MOD_CONFIGS_DIR=/opt/mc-sync/mod_configs \
    DATAPACKS_DIR=/opt/mc-sync/datapacks \
    PYTHONPATH=/opt/mc-sync:/opt/mc-sync/vendor \
    ALLOW_FLIGHT=true

WORKDIR /data

COPY --from=py-deps /opt/mc-sync/vendor /opt/mc-sync/vendor
COPY sync_mods /opt/mc-sync/sync_mods
COPY sync_mod_configurations /opt/mc-sync/sync_mod_configurations
COPY sync_datapacks /opt/mc-sync/sync_datapacks
COPY mods /opt/mc-sync/mod_configs
COPY datapacks /opt/mc-sync/datapacks
COPY docker-entrypoint.sh /opt/mc-sync/docker-entrypoint.sh

RUN chmod 755 /opt/mc-sync/docker-entrypoint.sh && \
    find /opt/mc-sync -name "__pycache__" -type d -prune -exec rm -rf {} + && \
    rm -rf /opt/mc-sync/sync_mods/tests \
           /opt/mc-sync/sync_mod_configurations/tests \
           /opt/mc-sync/sync_datapacks/tests \
           /opt/mc-sync/mod_configs/_bridge/tests \
           /opt/mc-sync/datapacks/_bridge/tests && \
    find /opt/mc-sync/mod_configs -maxdepth 2 \( -name "test_*.py" -o -name "AGENTS.md" -o -name ".agents" \) -exec rm -rf {} + && \
    find /opt/mc-sync/datapacks -maxdepth 2 \( -name "test_*.py" -o -name "AGENTS.md" -o -name ".agents" \) -exec rm -rf {} +

ENTRYPOINT ["/opt/mc-sync/docker-entrypoint.sh"]
