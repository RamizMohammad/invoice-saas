# Production frontend: TanStack Start built as a Node server (~50 MB at idle).
# VITE_API_URL is baked in at build time: the browser calls it directly.
FROM node:22-trixie-slim AS build
WORKDIR /app
# Dependencies come from bun.lock (as in CI and Lovable). A plain `npm install` resolves the
# tree from scratch and fails on it with "Cannot read properties of null (reading 'edgesOut')".
RUN npm install -g bun@1.4.5 --no-audit --no-fund
COPY package.json bun.lock ./
RUN bun install --frozen-lockfile
COPY . .
ARG VITE_API_URL=http://localhost:8001
ENV VITE_API_URL=$VITE_API_URL NITRO_PRESET=node-server
RUN npm run build

FROM node:22-trixie-slim
WORKDIR /app
COPY --from=build /app/.output ./.output
USER node
ENV HOST=0.0.0.0 PORT=8080 NODE_OPTIONS=--max-old-space-size=128
EXPOSE 8080
CMD ["node", ".output/server/index.mjs"]
