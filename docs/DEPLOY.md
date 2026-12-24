# Render evaluation demo

[Storefront](https://tomato-live-6kdq.onrender.com/) · [Swagger](https://tomato-live-6kdq.onrender.com/docs) · [OpenAPI](https://tomato-live-6kdq.onrender.com/openapi.json)

The [Blueprint](../render.yaml) builds React and FastAPI into one Docker image. One web instance runs the API, a dedicated PostgreSQL outbox worker. Supabase Postgres stores orders in the private tomato schema. Configure DATABASE_URL as a Render secret using the Supabase session pooler on port 5432 with sslmode=verify-full and sslrootcert=/src/app/supabase-root.crt. The application role must own its private schema and use it as its search path. Keep the schema inaccessible to anonymous and authenticated Data API roles. The [Supabase CA certificate](https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt) is bundled with the application. Render Key Value handles Redis GEO, heartbeats and tracking notifications. RabbitMQ and Grafana remain part of the local stack. Keep the hosted service at one instance because it includes the expiry loop.

Migrations 003–005 index pending work and add transactional order and dispatch functions. Three worker threads claim up to 16 dispatch events each using `FOR UPDATE SKIP LOCKED`. They share Redis GEO lookups within each batch and check heartbeat keys before reserving slots. PostgreSQL locks the order and enforces unique active reservations. Separate loops expire offers and batch tracking notifications so an SSE backlog does not block dispatch.

The public test hooks and known webhook secret are intentional for evaluation. Never use real payments or personal data. The hosted service uses grounded fallback support unless a private GROQ_API_KEY is configured in Render. The free instance sleeps after 15 idle minutes, which pauses dispatch. The free database is subject to [Supabase inactivity and usage limits](https://supabase.com/pricing). See [Render free limits](https://render.com/docs/free).

For a local check, build with `docker build -f Dockerfile.render -t tomato-render:check .` and run `docker compose -p tomato-render-check -f docker-compose.yml -f compose.render-check.yml up -d rendercheck` after generating the local .env. Open http://127.0.0.1:18181/.

# Deploy to an existing Linux VM

```mermaid
flowchart LR
 Internet -->|HTTPS 443| Caddy
 subgraph VM
 Caddy --> API
 API --> PostgreSQL & Redis & RabbitMQ
 Publisher --> PostgreSQL & RabbitMQ
 Beat --> RabbitMQ
 RabbitMQ --> Worker
 Worker --> Redis & PostgreSQL
 PostgreSQL --> Disk[(Persistent volumes)]
 RabbitMQ --> Disk
 Caddy --> Disk
 end
```

No provider or price is assumed. Use a host with Docker Engine and Compose v2, persistent disk, public DNS pointing to the VM and inbound TCP 80 and 443. Restrict SSH to trusted addresses. No public database or management ports are needed.

1. Create a fresh public GitHub repository after assessment unlock. Review the files before publication. With authenticated GitHub CLI run the following from the root.

```powershell
git add .
git diff --cached --stat
git commit -m "Build Tomato Live order dispatch and tracking backend"
gh repo create tomato-live --public --source=. --remote=origin --push
gh repo view --json createdAt,url,visibility
```

2. Clone the resulting repository on the VM. Generate independent secrets there. Never upload the local .env or a development database.

```bash
cd tomato-live
umask 077
python3 setup.py
nano .env
```

Set DOMAIN to the real hostname without a protocol. Keep ENABLE_EVAL_ACTORS=false on ordinary deployments. On a separate assessment stack only, set ENABLE_EVAL_ACTORS=true and PAYMENT_WEBHOOK_SECRET=whsec_aiopen_r2_test. Use a new JWT secret and database. Set GROQ_API_KEY for live support. Configure a strong GRAFANA_PASSWORD if using monitoring. The actor endpoint issues unauthenticated test identities. Remove this deployment or disable the hook and rotate secrets immediately after evaluation.

3. Launch and verify.

```bash
export COMPOSE_FILE=docker-compose.yml:compose.prod.yml
docker compose config --quiet
docker compose build api
docker compose up -d --wait --wait-timeout 180
docker compose ps
docker compose exec api alembic current
domain=$(sed -n 's/^DOMAIN=//p' .env)
curl -fsS "https://$domain/health/ready"
curl -fsS "https://$domain/docs" >/dev/null
curl -fsS "https://$domain/openapi.json" | python3 -c 'import sys,json; print(*json.load(sys.stdin)["paths"],sep="\n")'
```

Caddy manages certificates and streams SSE immediately. The API loopback port remains accessible for VM diagnostics. The public proxy blocks metrics. Review proxy client-IP handling before opening traffic, since IP limits behind the proxy can be shared. Back up PostgreSQL with pg_dump, protect backups and rehearse restoration before upgrades. Image rebuild and Compose recreation run migrations. Schema downgrade 001 deletes project tables and is unsuitable for routine rollback.

Run the assessment workflow over HTTPS from an authorized client and inspect assignment and streaming behavior. Only local Compose configuration, application traffic and monitoring were checked here. No public URL, CI run or TLS certificate is claimed.
