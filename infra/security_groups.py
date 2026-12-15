"""
One security group per role, no shared group (see DEPLOYMENT.md, "Network security"):
  - proxy-sg: 80/443 from anywhere, 22 only from the admin CIDRs.
  - <service>-sg (one per backend): its app port and 22, only from members of proxy-sg.

No group has a rule that admits its own members, so the backends cannot reach each
other; only the reverse-proxy can reach them. The VMs' ports are put in these groups
with `enforce=True` (compute.py), which also takes them out of OpenStack's `default`
group -- `default` admits all traffic between its members.

Postgres and Redis publish no host ports (docker-compose.yml), so they need no rule.
If the worker ever moves to its own VM, add a rule for 5432/6379 then.
"""
import pulumi
import pulumi_openstack as openstack


def _tcp_rule(name, sg, port, description, remote_ip_prefix=None, remote_group_id=None):
    openstack.networking.SecGroupRule(
        name,
        security_group_id=sg.id,
        direction="ingress",
        ethertype="IPv4",
        protocol="tcp",
        port_range_min=port,
        port_range_max=port,
        remote_ip_prefix=remote_ip_prefix,
        remote_group_id=remote_group_id,
        description=description,
    )


def create_security_groups(config: pulumi.Config, services: dict):
    """Returns (proxy_sg, {service name: its sg})."""
    admin_cidrs = config.require_object("adminCidrs")
    if not admin_cidrs or any(c in ("0.0.0.0/0", "::/0") for c in admin_cidrs):
        raise ValueError("adminCidrs must list your admin IPs/CIDRs, never 0.0.0.0/0")

    proxy_sg = openstack.networking.SecGroup(
        "proxy-sg",
        name="proxy-sg",
        description="Reverse-proxy/bastion: public HTTP(S); SSH only from admin CIDRs",
    )
    _tcp_rule("proxy-sg-http", proxy_sg, 80, "ACME HTTP-01 + HTTP->HTTPS redirect", remote_ip_prefix="0.0.0.0/0")
    _tcp_rule("proxy-sg-https", proxy_sg, 443, "Public HTTPS", remote_ip_prefix="0.0.0.0/0")
    for i, cidr in enumerate(admin_cidrs):
        _tcp_rule(f"proxy-sg-ssh-{i}", proxy_sg, 22, "SSH bastion: admin only", remote_ip_prefix=cidr)

    service_sgs = {}
    for name, svc in services.items():
        sg = openstack.networking.SecGroup(
            f"{name}-sg",
            name=f"{name}-sg",
            description=f"{name}: app port and SSH from the reverse-proxy only",
        )
        _tcp_rule(f"{name}-sg-app", sg, int(svc["port"]), "App traffic from Nginx", remote_group_id=proxy_sg.id)
        _tcp_rule(f"{name}-sg-ssh", sg, 22, "SSH via the bastion", remote_group_id=proxy_sg.id)
        service_sgs[name] = sg

    return proxy_sg, service_sgs
