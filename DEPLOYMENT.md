# Diet Network Ancestry Platform — Deployment Guide

This repo now contains, in addition to the original Diet Network model code
(`Dietnet_inference/`, `Dietnet_train_and_evaluate/`), a full web platform
that lets registered users upload genotype data and get ancestry
predictions from the pretrained inference ensemble. Layout:

```
backend/    FastAPI: auth, email verification, CAPTCHA, upload intake, job API, SMTP
worker/     Celery worker: VCF/bgen -> PLINK -> infer.sh -> parse, + 30-day cleanup task
frontend/   SvelteKit: signup/login, drag-and-drop upload, job dashboard, results view
infra/      Arbutus: Pulumi (DietNet's security groups, encrypted volume, bootstrap),
            the DietNet site for the shared Nginx proxy, host firewall script
ops/        Zenodo model-file fetch script, 1KGP fold partition, usage-statistics SQL
docker-compose.yml, Caddyfile          the runtime stack (Caddy/TLS, frontend, backend,
                                        worker, beat, Postgres, Redis) -- used as-is,
                                        with no overlay, for the Arbutus deploy below
docker-compose.dev.yml                 overlay for a laptop: drops Caddy/TLS, adds MailHog
docker-compose.local-test.yml,
localDeployICM.sh                      overlay + launcher for smoke-testing the real
                                        Caddy/TLS topology on a shared non-Arbutus server
```

Three different things run this compose file, and only one of them is "the same as Compute Canada": the base `docker-compose.yml` alone *is* the Arbutus/production topology, so a laptop or shared-server run either has to drop pieces of it (dev) or can layer on top of it unchanged (local-test) to approximate prod. See "Where this differs from Compute Canada" under each section below.

## Architecture

```
Internet -> Nginx (reverse-proxy VM, TLS) -> Caddy (DietNet VM, TLS) -> SvelteKit (frontend)
                                                                     -> FastAPI (backend) -> Postgres
                                                                                           -> Redis -> Celery worker(s)
                                                                                                       (PLINK convert + infer.sh + parse)
                                                                                                       -> Encrypted Cinder volume (uploads/results)
```

Postgres and Redis publish no host ports; they're reachable only from
other containers on the compose `internal` network. The worker is
structured so it can move to its own instance later (Redis/Postgres URLs
are already environment-driven) without any code changes — only a
security-group rule and those two env vars would change.

## How the platform runs the model

The worker never changes the model code; it prepares the upload, then calls
`Dietnet_inference/infer.sh` with seven arguments
(`<plink> <code dir> <model files dir> <PLINK prefix> <output name> 5 3`,
i.e. 5 folds x 3 repeats = 15 models). See `run_infer` in
`worker/worker/pipeline.py`.

- **Pre-flight checks**, before any model runs: upload size (backend,
  `MAX_UPLOAD_MB`), then in `worker/worker/tasks.py` at most `MAX_SAMPLES` samples, at least 1,000 of the panel's
  229,986 SNPs, and alleles matching the panel (at most 5 % swapped or
  strand-flipped). A failed check ends the job with a plain message.
- **Quality check inside `infer.sh`:** the 15 models are scored on the 1000
  Genomes samples each one never trained on (fold partition in
  `ops/dietnet_1kgp/`), using only the SNPs the upload shares with the panel.
  Below 95 % mean continent accuracy the job stops and the user is told the
  accuracy reached.
- **Outputs** in the job's `results/` folder, all shipped in the encrypted
  zip: the platform's results table and job log, `infer.sh`'s predictions
  tables and SNP lists, and two bar plots and two PCA plots.
- **CPU threads:** each job's PyTorch is capped at
  `INFERENCE_THREADS` (default: cores / `CELERY_WORKER_CONCURRENCY`), so 9
  jobs at once don't fight over the CPU.

## Local development

```bash
cp .env.example .env          # edit POSTGRES_PASSWORD/JWT_SECRET at minimum
cp frontend/.env.example frontend/.env
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
```

This starts everything over plain HTTP without Caddy/TLS, with CAPTCHA
disabled (Cloudflare's public always-pass Turnstile test key is wired in)
and a local MailHog instance so you can view "sent" emails at
http://localhost:8025 instead of configuring a real SMTP relay. The
frontend dev server is at http://localhost:5173, the API at
http://localhost:8000.

Building the `worker` image downloads the ~GB-scale pretrained model
files from Zenodo on first build (`ops/scripts/fetch_zenodo_models.sh`) —
expect the first `docker compose build worker` to take a while; it is not
repeated on every job.

**Where this differs from Compute Canada:** the `caddy` container doesn't
run at all here (`profiles: ["disabled-in-dev"]`), so there's no TLS
reverse proxy and no single origin — frontend and backend are two
separate plain-HTTP ports. That's fine for UI/API development but it
doesn't exercise the Caddy config, cookie/CORS behavior across an
origin, or MailHog's absence (a real SMTP relay). Use the local-test
setup below when you need to validate closer to what actually runs on
Arbutus.

## Local test deploy on a shared server (e.g. ICM)

```bash
cp .env.example .env   # edit POSTGRES_PASSWORD/JWT_SECRET/SMTP_HOST at minimum
./localDeployICM.sh
```

This is the middle ground between the dev overlay above and a real
Arbutus deploy: it runs `docker-compose.yml` with the
`docker-compose.local-test.yml` overlay
(`docker compose -f docker-compose.yml -f docker-compose.local-test.yml up --build -d`,
which is what [localDeployICM.sh](localDeployICM.sh) wraps), keeping the **real
production topology** — Caddy terminating TLS in front of
frontend+backend, Postgres/Redis reachable only on the internal network —
instead of dropping it like the dev overlay does. It exists for testing
on a shared, non-Arbutus box that already runs other projects' containers
on the default ports: Caddy's host ports move to 8080/8443 (set directly
in `docker-compose.yml`, since Compose appends rather than replaces
list-type keys like `ports` across `-f` files — remapping them from an
overlay wouldn't work), and MailHog + a CAPTCHA test key stand in for a
real SMTP relay and Turnstile keys, the same as in dev.

**Where this differs from Compute Canada:** there is no Nginx reverse-proxy in front
(on Arbutus it holds the Let's Encrypt cert and Caddy's internal cert is only for the
private hop), MailHog instead of a real SMTP relay, and CAPTCHA disabled. The ports
(8080/8443) are the same. The container topology itself —
which services exist and how they talk to each other — is identical to
Arbutus. Tear down with `./localDeployICM.sh down`.

## Deploying to Arbutus (behind the shared reverse-proxy)

```
                     Internet
                        |
              206.12.101.170 (floating IP)
                        |
   reverse-proxy 192.168.52.179: Nginx (TLS, Let's Encrypt) + SSH bastion
                        |           private network 192.168.52.0/24
        +---------------+----------------+
        v               v                v
  Metabolomics .213  FiveX .162      DietNet .49
                                    Caddy :8443 (internal TLS,
                                    verified by Nginx)
```

The VMs, their network, the reverse-proxy and its security groups belong to the infra
team's setup (Raphaël Poujol). DietNet follows their conventions:
- no dedicated floating IP;
- `admin-ssh-private` for SSH administration;
- `app-dietnet` for application traffic from the reverse-proxy;
- public HTTPS on the reverse-proxy;
- PostgreSQL and Redis internal to the VM.

Everything here touches **only the DietNet VM**, plus one added site on the proxy.

### Network security

- **Security groups: the infra team's, not ours.** Pulumi creates no group. It looks up
  `admin-ssh-private` and `app-dietnet` by name and makes them the DietNet port's only
  groups (`enforce=True`). That also removes OpenStack's `default` group, which admits
  all traffic between its members.
  - `app-dietnet` must allow TCP 8443 from the reverse-proxy.
  - `admin-ssh-private` must allow SSH only from the bastion, **not from its own
    members**. A rule that admits its own members would let every VM in the group SSH
    to every other VM.
  - Check both with `openstack security group rule list <name>`.
- **Host firewall on the DietNet VM** (`infra/scripts/backend_firewall.sh`, iptables,
  persisted, applied by the bootstrap).
  - In: only from 192.168.52.179.
  - Out: no new connections to the subnet, except to the proxy and for DNS/DHCP.
  - The same rules go in Docker's `DOCKER-USER` chain, because published container
    ports bypass INPUT.
  - This blocks the other VMs even if a security group is misconfigured.
- **TLS on both hops.** Nginx terminates public TLS. It re-encrypts to Caddy on the
  DietNet VM (`tls internal`) and verifies that certificate against Caddy's root
  (`proxy_ssl_verify`).
- **Real client IPs.** Nginx *overwrites* `X-Forwarded-For` with the client's address.
  Caddy accepts that header only from `TRUSTED_PROXIES` (the proxy). The backend's rate
  limits and `audit_log` therefore see the real client, and a client cannot fake its IP.
- **Admin access** goes through the bastion only:
  `ssh -J <user>@206.12.101.170 ubuntu@192.168.52.49`.

### Steps

1. **Pulumi** (needs an Arbutus Application Credential):

   ```bash
   cd infra
   uv venv venv && VIRTUAL_ENV=$PWD/venv uv pip install -r requirements.txt python-openstackclient pytest
   ./venv/bin/python -m pytest -q test_infra.py    # offline check of the program

   cp clouds.yaml.example clouds.yaml              # fill in the Application Credential
   export OS_CLIENT_CONFIG_FILE=$(pwd)/clouds.yaml
   ./venv/bin/openstack security group rule list app-dietnet         # expect 8443 from the proxy
   ./venv/bin/openstack security group rule list admin-ssh-private   # expect 22 from the bastion only

   pulumi login file://$HOME/.pulumi-state         # state stays on this machine
   pulumi stack init arbutus
   cp Pulumi.arbutus.yaml.example Pulumi.arbutus.yaml   # network names, domain, volume type

   pulumi config set --secret dbPassword "$(openssl rand -base64 32)"
   pulumi config set --secret jwtSecret "$(openssl rand -base64 48)"
   pulumi config set --secret adminPassword "$(openssl rand -base64 24)"
   pulumi config set --secret smtpHost smtp.your-relay.example.org
   pulumi config set --secret smtpUsername your-smtp-user
   pulumi config set --secret smtpPassword your-smtp-password
   pulumi config set --secret turnstileSecretKey your-turnstile-secret
   pulumi config set --secret turnstileSiteKey your-turnstile-site-key

   pulumi preview   # must show only: DietNet port groups, the volume and its attachment
   pulumi up
   ```

   Before `pulumi up`, confirm that `volumeType` is an encrypted type (open item 2 below).

2. **DietNet VM.** Run the bootstrap, which:
   - installs Docker;
   - mounts the encrypted volume (found by its Cinder ID);
   - clones `gitRef`, writes `.env`, runs `docker compose up`;
   - applies the host firewall.

   ```bash
   pulumi stack output --show-secrets dietnet_bootstrap \
     | ssh -J <user>@206.12.101.170 ubuntu@192.168.52.49 'sudo bash'
   ```

   The first run takes a while (image builds and the Zenodo model download).
   Log: `/var/log/dietnet-bootstrap.log`.

3. **Add DietNet to the proxy.** First point DNS for the hostname at 206.12.101.170, and
   set the hostname in `infra/proxy/nginx/conf.d/dietnet.conf`. Then copy Caddy's root
   certificate to the proxy and add the site:

   ```bash
   ssh -J <user>@206.12.101.170 ubuntu@192.168.52.49 \
     'cd /opt/dietnet-platform && sudo docker compose exec -T caddy cat /data/caddy/pki/authorities/local/root.crt' \
     | ssh <user>@206.12.101.170 'sudo mkdir -p /etc/nginx/upstream-ca && sudo tee /etc/nginx/upstream-ca/dietnet-root.crt >/dev/null'
   # copy infra/proxy/ to the proxy, then on it:
   sudo ./add_site.sh nginx/conf.d/dietnet.conf <acme-email>
   ```

   `add_site.sh` changes nothing that belongs to other sites. Its snippets live under
   `/etc/nginx/snippets/dietnet/`. If `nginx -t` fails, it removes its site file again.
   Caddy's root is valid for 10 years; copy it again only if the `caddy_data` volume is
   ever deleted.

### Check it

- From the proxy, `nc -zv -w3 192.168.52.49 8443` succeeds. From FiveX or Metabolomics
  it times out, and so does the reverse direction, from DietNet to .162 and .213.
- `openstack port list --fixed-ip ip-address=192.168.52.49 --long` lists only
  `admin-ssh-private` and `app-dietnet`.
- `curl -I https://<dietnet-host>` returns 200 with HSTS. `eqtlbrowser-cag.mhi-omics.org`
  still works.
- An end-to-end job (sign up, upload, results email) completes, and `/admin`'s audit log
  shows your real IP.

### Config & secrets reference

| Key | Secret? | Notes |
|---|---|---|
| `reuseExistingNetwork`, `networkName`, `subnetName`, `externalNetworkName` | no | The existing project network (`openstack network list`, `openstack subnet list`) |
| `proxyIp` / `dietnetIp` | no | Private IPs of the reverse-proxy and the DietNet VM |
| `dietnetSecurityGroups` | no | The infra team's groups for the DietNet port (default `admin-ssh-private`, `app-dietnet`) |
| `dietnetDomain` | no | DietNet's public hostname (DNS A record pointing to 206.12.101.170) |
| `volumeSizeGb` / `volumeType` | no | `volumeType` must be an *encrypted* type |
| `gitRepoUrl` / `gitRef` | no | What the bootstrap clones and deploys |
| `dbPassword`, `jwtSecret`, `adminPassword`, `smtpHost`, `smtpUsername`, `smtpPassword`, `turnstileSecretKey`, `turnstileSiteKey` | **yes** | `pulumi config set --secret ...` only |

Nothing sensitive is ever committed. `.env`, `clouds.yaml`, `Pulumi.<stack>.yaml` and
`infra/venv/` are all gitignored; only the `.example` templates are tracked.

## Admin page

`/admin` shows a dashboard of jobs (completed, failed, per day, samples inferred) and
read-only, filterable views of the `jobs`, `users`, `audit_log` and
`email_verification_tokens` tables (`backend/app/routers/admin.py`). One account:
`ADMIN_USERNAME` (default `admin`) and `ADMIN_PASSWORD` from `.env`; an empty password
turns admin login off. Password and token hashes and the per-sample predictions are
never shown. Logins are rate-limited and recorded in `audit_log`.

## Concurrency and restarts

- **Processing** — `CELERY_WORKER_CONCURRENCY` (default 9) caps how many
  jobs run at once; the rest wait in the first-come-first-served Redis
  queue. The job page shows the queue position, and the "job started" email
  (`worker/worker/email.py`) tells users when theirs begins.
- **Restarts** — Redis keeps no queue on disk. When the worker starts it
  marks jobs that were running as failed ("interrupted by a platform
  restart, please upload again") and sends queued jobs again
  (`recover_interrupted_jobs` in `worker/worker/tasks.py`). Redeploy when no
  job is running if you can: check with
  `docker compose exec postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select status, count(*) from jobs group by status"`.

## Scaling the worker off the web VM

Provision a second instance on the same network. Expose Postgres and Redis on that
network by binding their ports, and ask the infra team for a group admitting 5432/6379
from the new VM. Point the worker's
`REDIS_URL`/`DATABASE_URL_SYNC` at them. No application code changes are required.

## Open items flagged for the PI / project owner

The build above uses documented defaults so nothing is blocked, but these
should be confirmed before going live:

1. **Hostname.** Agree DietNet's hostname with the infra team (DNS for
   `mhi-omics.org` is hosted at WordPress.com) and set it in the Pulumi config
   and `infra/proxy/nginx/conf.d/dietnet.conf`.
2. **`volumeType` must actually be an encrypted type — verify this
   yourself, nothing in the deploy checks it.** `infra/storage.py`
   requires a `volumeType` name but the Pulumi OpenStack provider has no
   way to look up an existing volume type's properties, so a
   non-encrypted type would deploy without error or warning — this is the
   platform's entire "encrypted at rest" guarantee for uploaded genotype
   data, and it rests on this one manual step. Before `pulumi up`, run
   `openstack volume type show <name>` against your project and confirm
   it carries an encryption association (ask your Alliance support
   contact if the output isn't self-explanatory); don't infer it from the
   type's name alone.
3. **SMTP relay.** Defaults to whatever `smtpHost`/port 587 you configure
   — pick the ICM/UdeM institutional relay or a transactional provider
   and set it via secret config.
4. **bgen without a `.sample` file.** Currently **required** — both
   `backend/app/routers/uploads.py` and the upload UI reject a bgen
   upload with no accompanying `.sample`. Relax this only if you can
   source sample IDs another way.
5. **REB / privacy sign-off.** Not a code question — confirm with your
   institution's Research Ethics Board and privacy/security officer
   before accepting real user genotype data. This platform implements
   the technical controls (consent capture, encryption, 30-day deletion,
   audit logging, data residency) but does not substitute for that
   review.
