# syntax=docker/dockerfile:1
# light-ocr sidecar for Bear Docs. Model and ONNX runtime come from the
# @arcships/light-ocr npm package (prebuilt for linux x64 and arm64).
FROM node:22-trixie-slim

WORKDIR /app
COPY package.json package-lock.json ./
# npm's download cache stays in a BuildKit cache between builds, not in the image.
RUN --mount=type=cache,target=/root/.npm npm ci --omit=dev --no-audit --no-fund
COPY src ./src
COPY LICENSE NOTICE ./

RUN groupadd -r ocr && useradd -r -g ocr ocr
USER ocr

ENV PORT=3000 \
    EXECUTION_MODE=cpu \
    QUEUE_CAPACITY=2 \
    OCR_THREADS=2 \
    IDLE_UNLOAD_SECONDS=120 \
    MALLOC_ARENA_MAX=2 \
    NODE_OPTIONS=--max-old-space-size=96

EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s CMD node -e "fetch('http://127.0.0.1:3000/api/v1/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node", "src/server.js"]
