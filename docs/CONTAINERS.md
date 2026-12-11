# Containers

The whole observatory starts with one command, so another team, CETL or a reviewer can run it with only
Docker installed (no Python, Node or PostgreSQL).

```
docker compose up --build        # first run: a few minutes; then open http://localhost:8080
docker compose down              # stop (the database stays in a Docker volume)
docker compose down -v           # stop AND delete the database
```

| Service | Image | What it does | Port on your computer |
|---|---|---|---|
| `db` | `postgis/postgis:16-3.4` | PostgreSQL with PostGIS. Holds the flows, ports, partners and the ingestion report. | 5433 (`DB_PORT`) |
| `etl` | built from `backend/` | One-shot loader: Census files -> ingestion pipeline -> database, ending with an accounting check. Exits when done. | none |
| `api` | built from `backend/` (`python:3.12-slim`) | FastAPI service reading from the database, including the smart agent. Has a health check. | 8000 (API and `/docs`) |
| `frontend` | build with `node:22-alpine`, serve with `nginx:1.27-alpine` | Serves the built site and forwards `/api` to the `api` service, so the browser sees one address and there are no CORS problems. | 8080 (`FRONTEND_PORT`) |

Start-up order: `db` healthy -> `etl` completes -> `api` healthy -> `frontend` starts. If the loader's
accounting check fails, nothing after it starts.

- Settings (database name, user, password, ports, pool size, failure-simulation switches) come from `.env`
  in the project folder. `DB_POOL_MAX` (default 30) is how many database connections the API may hold; the
  default of 10 failed under 20 simultaneous users in the load test.
- Failure demos: set `FO_SIMULATE_FAIL=agent` or `db` in the environment of the `api` service, then
  `docker compose up -d`. A real outage: `docker compose stop db`.
- **Frontend development** with hot reload: start only the back end in Docker
  (`docker compose up -d db etl api`), then `cd frontend && npm install && npm run dev` and open
  http://localhost:5173.
- After adding Census files: `docker compose run --rm etl`, then `docker compose restart api`.
- The `frontend` image is built from `frontend/Dockerfile` (two stages: build the static site, then
  serve it). The nginx image fills in `BACKEND_HOST` and `BACKEND_PORT` in `frontend/nginx.conf` when it starts.

Not done on purpose (prototype scope): HTTPS, authentication, image publishing, production-grade nginx
hardening, a secrets manager (the database password is in `.env`, which is committed for the local demo;
see the README before deploying anywhere real).

The CI workflow (`.github/workflows/ci.yml`) runs `docker compose up -d --build --wait` on every pull
request and checks that the site, the API through the site's proxy, the KPIs and the insights all answer.
