---
title: Deployment modes
type: code
sources: [code]
updated: 2026-12-15
---

# Deployment modes

One base compose file and three ways to run it
([DEPLOYMENT.md](../../DEPLOYMENT.md)).

| Mode | Command | Differs from production by |
|---|---|---|
| Dev (laptop) | `docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build` | No Caddy/TLS; frontend :5173 and API :8000 are separate origins; MailHog at :8025; CAPTCHA test key |
| Local test (shared server, e.g. ICM) | `./localDeployICM.sh` (wraps the `docker-compose.local-test.yml` overlay) | Ports 8080/8443, self-signed cert, MailHog, CAPTCHA off. Same container topology |
| Arbutus (production) | `cd infra && pulumi up`, then the proxy and bootstrap steps in DEPLOYMENT.md | — |

## Arbutus: behind the shared reverse-proxy

Four existing VMs on 192.168.52.0/24:
- the reverse-proxy 192.168.52.179 (floating IP 206.12.101.170: Nginx + certbot + SSH bastion);
- DietNet .49, FiveX .162 and Metabolomics .213.

Nginx routes by subdomain and re-encrypts to DietNet's Caddy (`tls internal`, port 8443),
verifying Caddy's root certificate.

The VMs, network, proxy and security groups follow the infra team's conventions
(Raphaël Poujol): no floating IP for DietNet, `admin-ssh-private` for SSH and
`app-dietnet` for app traffic from the proxy.

`pulumi up` touches only the DietNet VM. It does not create VMs or security groups. It:
- looks up those two groups and makes them the DietNet port's only groups (`enforce=True`,
  which removes `default`);
- creates and attaches the **encrypted** Cinder volume;
- exports the secret bootstrap script `dietnet_bootstrap`.

That script, run over `ssh -J`, installs Docker, mounts the volume by its Cinder ID,
clones `gitRef`, writes `.env`, runs `docker compose up`, and applies the host firewall
(`infra/scripts/backend_firewall.sh`). `infra/proxy/add_site.sh` adds DietNet to the live
proxy without touching other sites. Offline check: `python -m pytest infra/test_infra.py`. Secrets are
set only with `pulumi config set --secret`.

## Data on disk and schema migrations

- Postgres data and the `/data` uploads folder are bind-mounted from
  `${DATA_HOST_PATH}` ([docker-compose.yml:64](../../docker-compose.yml#L64)):
  `/mnt/data/{postgres,uploads}` on Arbutus (cloud-init sets `DATA_HOST_PATH=/mnt/data`,
  [user_data.sh.tmpl:101](../../infra/cloud-init/user_data.sh.tmpl#L101)), `./volumes/`
  locally, `tests/.volumes-test/` for the test suite.
- The backend's entrypoint runs `alembic upgrade head` before the app starts
  ([docker-entrypoint.sh](../../backend/docker-entrypoint.sh)), so a deploy or restart
  applies new migrations by itself. Current head: `7e2a91c4d5b8` (one active job per
  user as a unique index; drops the unused `refresh_tokens` table).
- **Redeploying during a job:** Redis keeps no queue on disk. On start-up the worker
  fails jobs that were running and re-sends queued ones
  ([worker pipeline](worker-pipeline.md#restarts)), so redeploy when nothing is running if possible.
- **No backup is set up.** Nothing in the repo runs `pg_dump` or snapshots the Cinder
  volume. Losing the volume loses every account, job row and usage statistic. A
  scheduled `pg_dump` or Cinder snapshot, kept on Canadian infrastructure, is an open item.

## Deployed state (checked 2026-12-02)

- **Local ICM stack** (`dietnetwork` project, 8080/8443 + MailHog): runs branch
  `webPlatform_inference` at `0c8a8d5` (quality check, PCA plots, numeric-ID fix),
  deployed 2026-12-02.
- **Arbutus**: not checked.
- The test suites run on their own isolated projects; see [Testing](testing.md).

## Things to verify by hand

- `volumeType` really is an encrypted type. Nothing in the deploy checks it, and the
  encryption-at-rest guarantee depends on it.
- The real subdomains (DNS records pointing to 206.12.101.170) and the FiveX/Metabolomics
  app ports, set in the Pulumi config and `infra/proxy/nginx/conf.d/`.
- The SMTP relay on port 587 (port 25 is blocked on Alliance cloud).
- **Caddy host ports** stay 8080/8443 on Arbutus: Nginx connects to `192.168.52.49:8443`.

## Scaling

To move the worker to its own VM: expose Postgres and Redis on the private network,
ask the infra team for a group admitting them, and point `REDIS_URL`/`DATABASE_URL_SYNC` at them.
No code changes are needed.

## See also
- [Web platform](web-platform.md)
- [Testing](testing.md)
- [Usage statistics](usage-statistics.md)
