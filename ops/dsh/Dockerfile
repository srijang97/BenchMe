FROM --platform=linux/arm64 node:24-bookworm-slim
ENV DSH_TELEMETRY_DISABLED=1
WORKDIR /opt/dsh
RUN npm install --global --ignore-scripts @deepseek-ai/dsh@0.1.1-rc.2 \
    @deepseek-ai/dsh-tools@0.1.1-rc.2 \
    && npm cache clean --force
COPY benchme-budget-core.mjs /usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-budget-core.mjs
COPY benchme-bounded-read-core.mjs /usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-bounded-read-core.mjs
COPY benchme-budget-plugin.mjs /usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-budget-plugin.mjs
RUN node --version && dsh --version
ENTRYPOINT ["dsh"]
