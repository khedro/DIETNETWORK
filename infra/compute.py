"""Adopts the existing DietNet VM: puts its port in the infra team's security groups,
attaches the encrypted data volume, and renders DietNet's bootstrap script.

The VM itself is not a Pulumi resource -- it was created by hand and is only looked up
by private IP, so `pulumi up`/`destroy` can never replace or delete it."""
import pathlib

import pulumi
import pulumi_openstack as openstack

_TEMPLATE_PATH = pathlib.Path(__file__).parent / "cloud-init" / "user_data.sh.tmpl"


def _render_user_data(values: dict) -> str:
    text = _TEMPLATE_PATH.read_text()
    for key, value in values.items():
        text = text.replace(f"__{key}__", str(value))
    return text


def attach_security_groups(network_id, dietnet_ip, security_group_ids):
    """Puts the DietNet VM's port in exactly these groups; enforce=True removes any
    other group, including `default`. No other VM's port is touched."""
    port = openstack.networking.get_port(network_id=network_id, fixed_ip=dietnet_ip)
    openstack.networking.PortSecGroupAssociate(
        "dietnet-port-sgs",
        port_id=port.id,
        security_group_ids=security_group_ids,
        enforce=True,
    )
    return port


def attach_data_volume(instance_id: str, data_volume: openstack.blockstorage.Volume):
    return openstack.compute.VolumeAttach(
        "dietnet-data-volume-attach",
        instance_id=instance_id,
        volume_id=data_volume.id,
    )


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
            lambda s: _render_user_data(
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
