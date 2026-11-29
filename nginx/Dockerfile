# The one public port: 8080. Stage 1 builds the React app; stage 2 serves it
# with nginx, which also sends /api and /ws to the backend.
# Build context is the repository root (see docker-compose.yml).

FROM node:22.11.0-alpine AS build
WORKDIR /app
# Dependencies first, so a code change does not reinstall them.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx/nginx.conf /etc/nginx/nginx.conf
COPY --from=build /app/dist/ /usr/share/nginx/html/
EXPOSE 8080
