"""The VMs' ports and DietNet's bootstrap script.

The VMs themselves are not Pulumi resources: they are looked up by private IP, so
`pulumi up`/`destroy` can never replace or delete them (importing an OpenStack instance
is fragile -- any attribute that differs, user_data included, can force a replace)."""
import pathlib

import pulumi
import pulumi_openstack as openstack

_TEMPLATE_PATH = pathlib.Path(__file__).parent / "cloud-init" / "user_data.sh.tmpl"


def _render_user_data(values: dict) -> str:
    text = _TEMPLATE_PATH.read_text()
    for key, value in values.items():
        text = text.replace(f"__{key}__", str(value))
    return text


def attach_security_groups(network_id: str, assignments: dict) -> dict:
    """assignments: {private IP: [SecGroup, ...]}. Makes those the port's only groups;
    enforce=True also removes any other group, `default` included. Returns {IP: port}."""
    ports = {}
    for ip, groups in assignments.items():
        port = openstack.networking.get_port(network_id=network_id, fixed_ip=ip)
        openstack.networking.PortSecGroupAssociate(
            f"port-sgs-{ip}",
            port_id=port.id,
            security_group_ids=[g.id for g in groups],
            enforce=True,
        )
        ports[ip] = port
    return ports


def _refuse_placeholders(secrets: dict):
    """A secret still set to TBD would deploy with a fake SMTP relay or CAPTCHA key, so
    the script refuses to run instead (the security groups can still be applied)."""
    todo = sorted(k for k, v in secrets.items() if v == "TBD")
    if todo:
        return f"#!/bin/bash\necho 'set these secrets first (pulumi config set --secret): {' '.join(todo)}' >&2\nexit 1\n"


def render_dietnet_bootstrap(config: pulumi.Config, proxy_ip: str, data_volume) -> pulumi.Output:
    """The first-boot script, run by hand over SSH on the existing VM (cloud-init only
    runs at creation). Holds secrets, so it is exported as a secret output."""
    domain = config.require("dietnetDomain")
    values = {
        "DOMAIN": domain,
        "PROXY_IP": proxy_ip,
        "FRONTEND_URL": f"https://{domain}",
        "PUBLIC_API_BASE_URL": f"https://{domain}/api",
        "GIT_REPO_URL": config.get("gitRepoUrl") or "https://github.com/HussinLab/DIETNETWORK.git",
        "GIT_REF": config.get("gitRef") or "main",
        "RETENTION_DAYS": config.get("retentionDays") or "30",
        "DELETE_RAW_AFTER_SUCCESS": config.get("deleteRawAfterSuccess") or "true",
        "SMTP_PORT": config.get("smtpPort") or "587",
        "SMTP_FROM": config.get("smtpFromAddress") or f"no-reply@{domain}",
    }
    secrets = pulumi.Output.all(
        data_volume_id=data_volume.id,
        db_password=config.require_secret("dbPassword"),
        jwt_secret=config.require_secret("jwtSecret"),
        admin_password=config.require_secret("adminPassword"),
        smtp_host=config.require_secret("smtpHost"),
        smtp_username=config.get_secret("smtpUsername") or pulumi.Output.from_input(""),
        smtp_password=config.get_secret("smtpPassword") or pulumi.Output.from_input(""),
        turnstile_secret=config.require_secret("turnstileSecretKey"),
        turnstile_site_key=config.get_secret("turnstileSiteKey") or pulumi.Output.from_input(""),
    )
    return pulumi.Output.secret(
        secrets.apply(
            lambda s: _refuse_placeholders(s) or _render_user_data(
                {
                    **values,
                    "DATA_VOLUME_ID": s["data_volume_id"],
                    "POSTGRES_PASSWORD": s["db_password"],
                    "JWT_SECRET": s["jwt_secret"],
                    "ADMIN_PASSWORD": s["admin_password"],
                    "SMTP_HOST": s["smtp_host"],
                    "SMTP_USERNAME": s["smtp_username"],
                    "SMTP_PASSWORD": s["smtp_password"],
                    "TURNSTILE_SECRET": s["turnstile_secret"],
                    "TURNSTILE_SITE_KEY": s["turnstile_site_key"],
                }
            )
        )
    )
