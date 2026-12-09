# Official release image, pinned to the verified multi-architecture manifest.
# Packaging pattern follows the pinned Hermes Docker guide; see PROCESS_LOG.md.
FROM tailscale/tailscale:v1.104.4@sha256:ed6480b33c6eb67c9cbd203ed42b9fb57e361986725b6856def71b7a3d9e276c AS tailscale
FROM nousresearch/hermes-agent:v0.22.7@sha256:e6d81ae52ebf6a43efa529701405509f20054ba818f179ddd748bed4f8af584c
USER root
# Separate locked PM environment for keyless search; preserve Hermes' sealed venv.
RUN cd /opt/hermes && python3 -m pm.build_env --source /opt/hermes \
    --python /usr/local/bin/python3 --cache /opt/hermes/uv-cache \
    --out /app/search-venv --extra ddgs --no-install-project --sealed
COPY --from=tailscale /usr/local/bin/tailscale /usr/local/bin/tailscale
COPY --from=tailscale /usr/local/bin/tailscaled /usr/local/bin/tailscaled
COPY --chown=10000:10000 src/ /app/src/
COPY --chown=10000:10000 tests/ /app/tests/
COPY --chown=10000:10000 config/SOUL.md /app/config/SOUL.md
COPY --chown=10000:10000 config/memories/USER.md /app/config/memories/USER.md
COPY --chown=10000:10000 config/skills/ /app/config/skills/
COPY --chown=10000:10000 config/scripts/ /app/config/scripts/
RUN mkdir -p /mnt/cardinal-state /opt/data && chown 10000:10000 /mnt/cardinal-state /opt/data
ENV PYTHONPATH=/app/src:/opt/hermes PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HERMES_HOME=/opt/data HERMES_DASHBOARD=0
USER 10000:10000
WORKDIR /opt/hermes
RUN /app/search-venv/bin/python -c "import ddgs" && /opt/hermes/.venv/bin/python -c "import httpx, socksio; import a3_assistant.runtime" && /opt/hermes/.venv/bin/python -m unittest discover -s /app/tests
EXPOSE 8080
# Application supervision is explicit; the sealed Hermes gateway runs as a child.
ENTRYPOINT ["/opt/hermes/.venv/bin/python", "-m", "a3_assistant.runtime"]
