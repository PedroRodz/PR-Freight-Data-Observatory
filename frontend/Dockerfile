# Freight Data Observatory: frontend (React + Vite, served by nginx)
# Build from this folder:  docker build -t freight-observatory-frontend .

# ── Stage 1: build the static site ─────────────────────────────────
FROM node:22-alpine AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Leave VITE_API_BASE_URL empty: the browser calls /api on its own origin and nginx forwards it to the backend
RUN npm run build

# ── Stage 2: serve it ──────────────────────────────────────────────
FROM nginx:1.27-alpine
# The nginx image fills in ${BACKEND_HOST} and ${BACKEND_PORT} from the environment when it starts
ENV BACKEND_HOST=api \
    BACKEND_PORT=8000
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
