FROM --platform=linux/arm64 node:24-bookworm-slim
ENV DSH_TELEMETRY_DISABLED=1
WORKDIR /opt/dsh
RUN npm install --global --ignore-scripts @deepseek-ai/dsh@0.1.1-rc.2 \
    && npm cache clean --force
RUN node --version && dsh --version
ENTRYPOINT ["dsh"]
