FROM ghcr.io/anomalyco/opencode@sha256:2f2e2256fd67fe73c62c60a5a0fd0784836df08373d57e08ab3d62c8a9a47190

# The pinned official OpenCode image is based on alpine:3.24.1.
RUN addgroup -S -g 10001 opencode \
    && adduser -S -D -u 10001 -G opencode -h /home/opencode opencode
USER opencode
ENV HOME=/home/opencode
