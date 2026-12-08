FROM itzg/minecraft-server:latest

# Default ALLOW_FLIGHT=true to prevent vanilla anti-fly false positives on deep falls
# and modded movement (overridable via docker-compose.yml / environment).
ENV MC_DATA_DIR=/data \
    MOD_CONFIGS_DIR=/opt/mc-sync/mod_configs \
    PYTHONPATH=/opt/mc-sync \
    ALLOW_FLIGHT=true

WORKDIR /data

COPY sync_mods /opt/mc-sync/sync_mods
COPY sync_mod_configurations /opt/mc-sync/sync_mod_configurations
COPY mods /opt/mc-sync/mod_configs
COPY docker-entrypoint.sh /opt/mc-sync/docker-entrypoint.sh

RUN chmod 755 /opt/mc-sync/docker-entrypoint.sh && \
    find /opt/mc-sync -name "__pycache__" -type d -prune -exec rm -rf {} + && \
    rm -rf /opt/mc-sync/sync_mods/tests \
           /opt/mc-sync/sync_mod_configurations/tests \
           /opt/mc-sync/mod_configs/_bridge/tests && \
    find /opt/mc-sync/mod_configs -maxdepth 2 \( -name "test_*.py" -o -name "AGENTS.md" -o -name ".agents" \) -exec rm -rf {} +

ENTRYPOINT ["/opt/mc-sync/docker-entrypoint.sh"]
