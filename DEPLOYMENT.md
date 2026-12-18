# Diet Network Ancestry Platform — Deployment Guide

This repo now contains, in addition to the original Diet Network model code
(`Dietnet_inference/`, `Dietnet_train_and_evaluate/`), a full web platform
that lets registered users upload genotype data and get ancestry
predictions from the pretrained inference ensemble. Layout:

```
backend/    FastAPI: auth, email verification, CAPTCHA, upload intake, job API, SMTP
worker/     Celery worker: VCF/bgen -> PLINK -> infer.sh -> parse, + 30-day cleanup task
frontend/   SvelteKit: signup/login, drag-and-drop upload, job dashboard, results view
infra/      Arbutus: Pulumi (security groups, port groups, DietNet's data volume and
            bootstrap), the DietNet site for the shared Nginx proxy, host firewall script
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
   reverse-proxy 192.168.52.179  [web-public, admin-ssh-public]
   Nginx (Let's Encrypt TLS, routes by hostname) + SSH bastion
                           |        private network def-hussinju-dev-network, 192.168.52.0/24
              +------------+-------------+
              v                          v
   fivex-new 192.168.52.41      dietnet-instance 192.168.52.49
   [app-fivex, admin-ssh-private]  [app-dietnet, admin-ssh-private]
   HTTP :80                     Caddy :8443 (internal TLS, verified by Nginx)
                                LUKS-encrypted data volume (dietnet-data)
```

All three VMs use persistent (`p`) flavors. `infra/` (Pulumi) owns everything around
them, but not the VMs themselves, which it only looks up:
- the security groups and their rules;
- which groups each VM port is in;
- DietNet's data volume;
- DietNet's bootstrap script.

The groups and the volume existed before (made by hand, or by the first deploy); the
first `pulumi up` adopts them through `importIds`.

### Network security

One network and one security group per role. No group admits its own members, so the
backends cannot reach each other (`infra/security_groups.py`):

| Group | Rule | On |
|---|---|---|
| `web-public` | 80, 443 from anywhere | reverse-proxy |
| `admin-ssh-public` | 22 from each admin's IP (`adminSshCidrs`) | reverse-proxy |
| `admin-ssh-private` | 22 from 192.168.52.179 only | every backend |
| `app-<service>` | the service's port from 192.168.52.179 only | that backend |

- Each port's groups are enforced (`enforce=True`), so no port is in OpenStack's
  `default` group, which admits all traffic between its members.
- **Host firewall** on each backend (`infra/scripts/backend_firewall.sh`, iptables,
  persisted). DietNet's bootstrap applies it; on FiveX, run it by hand.
  - In: only from the proxy.
  - Out: no new connections to the subnet, except the proxy and DNS/DHCP.
  - The same rules go in Docker's `DOCKER-USER` chain, because published container
    ports bypass INPUT.
- **TLS on both hops** for DietNet. Nginx terminates public TLS. It re-encrypts to Caddy
  (`tls internal`) and verifies Caddy's root (`proxy_ssl_verify`). FiveX's hop is still
  plain HTTP on :80.
- **Real client IPs.** Nginx overwrites `X-Forwarded-For`, and Caddy trusts it only from
  `TRUSTED_PROXIES` (the proxy). Rate limits and `audit_log` see the real client.
- **Encryption at rest.** Arbutus has no encrypted volume type (`openstack volume type
  list`: `rbd1`, `high_performance`), so the bootstrap encrypts `dietnet-data` with LUKS
  inside the VM. The key file is on the VM's root disk. That protects the data on the
  storage cluster, in snapshots and on a detached volume, but not against root on the
  VM. **Keep a copy of `/etc/luks/dietnet-data.key` off the VM** (e.g. a password
  manager); without it the data cannot be recovered.
- **Admin access** goes through the bastion only:
  `ssh -J <you>@206.12.101.170 ubuntu@192.168.52.49`.

### Steps

1. **Tools and credentials** (once, on the machine you deploy from):

   ```bash
   cd infra
   UV_PROJECT_ENVIRONMENT=venv uv sync                 # Pulumi SDK, pytest, openstack CLI
   ./venv/bin/python -m pytest -q test_infra.py        # offline check of the program
   # Pulumi CLI: https://www.pulumi.com/docs/install/ (e.g. into ~/.pulumi/bin)

   export OS_CLIENT_CONFIG_FILE=$PWD/clouds.yaml OS_CLOUD=openstack   # Application Credential, chmod 600
   pulumi login file://$HOME/.pulumi-state             # state stays on this machine, not Pulumi Cloud
   export PULUMI_CONFIG_PASSPHRASE_FILE=$HOME/.pulumi-state/arbutus.passphrase
   pulumi stack init arbutus
   cp Pulumi.arbutus.yaml.example Pulumi.arbutus.yaml  # then fill in, incl. importIds
   ```

   Secrets go in with `pulumi config set --secret`:
   `dbPassword`, `jwtSecret`, `adminPassword` (generate with `openssl rand`), then
   `smtpHost`, `smtpUsername`, `smtpPassword`, `turnstileSecretKey`, `turnstileSiteKey`.
   A secret left as `TBD` makes `dietnet_bootstrap` refuse to run.

2. **Adopt and apply:**

   ```bash
   pulumi preview --diff
   pulumi up
   ```

   On the first run, `preview` must show only:
   - imports of the existing groups, rules, `dietnet-data` and its attachment;
   - creation of `app-dietnet` and its rule;
   - creation of the three port group assignments (the proxy and FiveX keep the groups
     they already have).

   No update, replace or delete. After that, `importIds` can be removed from the config.

3. **Clean up the leftovers** from the first deploy (not managed by Pulumi). Check
   nothing uses them first:

   ```bash
   openstack security group delete dietnet-web-sg dietnet-internal-sg
   openstack floating ip delete 134.87.8.105          # unused; the proxy has the only public IP
   ```

   Also decide on the unattached volumes `fivex-legacy-backup` and `shiny-demo-volume`,
   and the keypair `dietnet_2`.

4. **DietNet VM.** Run the bootstrap, which:
   - installs Docker;
   - LUKS-encrypts and mounts `dietnet-data`;
   - clones `gitRef`, writes `.env`, runs `docker compose up`;
   - applies the host firewall.

   ```bash
   pulumi stack output --show-secrets dietnet_bootstrap \
     | ssh -J <you>@206.12.101.170 ubuntu@192.168.52.49 'sudo bash'
   ```

   If `dietnet-data` still holds the unencrypted filesystem from the first deploy, the
   script stops. Back up anything you need, then rerun with
   `'sudo WIPE_DATA_VOLUME=yes bash'` to erase and encrypt it. Afterwards, copy
   `/etc/luks/dietnet-data.key` somewhere safe off the VM.
   Log: `/var/log/dietnet-bootstrap.log`.

5. **Add DietNet to the proxy.** First point DNS for the hostname at 206.12.101.170 (the
   `mhi-omics.org` zone is hosted at WordPress.com), and set it in
   `infra/proxy/nginx/conf.d/dietnet.conf`. Then:

   ```bash
   ssh -J <you>@206.12.101.170 ubuntu@192.168.52.49 \
     'cd /opt/dietnet-platform && sudo docker compose exec -T caddy cat /data/caddy/pki/authorities/local/root.crt' \
     | ssh <you>@206.12.101.170 'sudo mkdir -p /etc/nginx/upstream-ca && sudo tee /etc/nginx/upstream-ca/dietnet-root.crt >/dev/null'
   # copy infra/proxy/ to the proxy, then on it:
   sudo ./add_site.sh nginx/conf.d/dietnet.conf <acme-email>
   ```

   `add_site.sh` changes nothing that belongs to other sites (its snippets live under
   `/etc/nginx/snippets/dietnet/`). If `nginx -t` fails, it removes its site file again.

6. **FiveX host firewall:** on fivex-new, run
   `sudo ./backend_firewall.sh 192.168.52.179 192.168.52.0/24 80` from `infra/scripts/`,
   after Docker if it uses Docker.

### Check it

- From the proxy, `nc -zv -w3 192.168.52.49 8443` succeeds. From fivex-new it times
  out, and so does the reverse direction (DietNet to .41).
- `openstack port list --server dietnet-instance --long` lists `app-dietnet` and
  `admin-ssh-private` only.
- `curl -I https://dietnet.mhi-omics.org` returns 200 with HSTS, and
  `https://eqtlbrowser-cag.mhi-omics.org` still works.
- On the VM, `lsblk -f` shows `/mnt/data` on `dietnet-data` (crypto_LUKS).
- An end-to-end job (sign up, upload, results email) completes, and `/admin`'s audit log
  shows your real IP.

### Config & secrets reference

| Key | Secret? | Notes |
|---|---|---|
| `networkName` | no | The project network (`def-hussinju-dev-network`) |
| `proxyIp` | no | The reverse-proxy's private IP |
| `services` | no | `{name: {ip, port, label, ruleDescription}}` per backend; must include `dietnet` (port 8443) |
| `adminSshCidrs` | no | `[{cidr, description}]` allowed to SSH to the bastion; `0.0.0.0/0` is refused |
| `importIds` | no | Logical name → existing OpenStack ID, for the first `pulumi up` only |
| `dietnetDomain` | no | DietNet's public hostname |
| `volumeSizeGb` / `volumeType` | no | Must match `dietnet-data` (50, `rbd1`) |
| `gitRepoUrl` / `gitRef` | no | What the bootstrap clones and deploys |
| `dbPassword`, `jwtSecret`, `adminPassword`, `smtpHost`, `smtpUsername`, `smtpPassword`, `turnstileSecretKey`, `turnstileSiteKey` | **yes** | `pulumi config set --secret ...` only |

Nothing sensitive is ever committed. `clouds.yaml`, `Pulumi.<stack>.yaml`, `.env` and
`infra/venv/` are gitignored; only the `.example` templates are tracked. The stack config
holds the admins' IPs and the encrypted secrets, so keep a backup of it next to the
Pulumi state (`~/.pulumi-state/`).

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
network by binding their ports, and add an `app-` style group admitting 5432/6379 from
the new VM (`infra/security_groups.py`). Point the worker's
`REDIS_URL`/`DATABASE_URL_SYNC` at them. No application code changes are required.

## Open items flagged for the PI / project owner

The build above uses documented defaults so nothing is blocked, but these
should be confirmed before going live:

1. **Hostname.** `dietnet.mhi-omics.org` is a placeholder. Confirm the name and
   add its DNS record (the `mhi-omics.org` zone is hosted at WordPress.com).
2. **Encryption at rest is LUKS inside the DietNet VM**, because Arbutus offers no
   encrypted volume type. The key file sits on the VM's root disk: keep a copy off
   the VM, and consider Clevis/Tang (key served by the proxy) if the REB/privacy
   review wants protection against a compromised VM as well.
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
