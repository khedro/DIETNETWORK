"""Offline check of the Pulumi program with mocked OpenStack (no credentials, no CLI):
    cd infra && python -m pytest -q test_infra.py
Asserts the security properties DEPLOYMENT.md relies on."""
import json
import os

import pulumi

PROJECT = "dietnet-platform"
CONFIG = {
    "proxyIp": "192.168.52.179",
    "services": {
        "dietnet": {"ip": "192.168.52.49", "port": 8443},
        "fivex": {"ip": "192.168.52.162", "port": 8000},
        "metabolomics": {"ip": "192.168.52.213", "port": 8001},
    },
    "adminCidrs": ["203.0.113.4/32"],
    "reuseExistingNetwork": "true",
    "networkName": "net",
    "subnetName": "subnet",
    "externalNetworkName": "ext",
    "volumeType": "Encrypted-LUKS",
    "dietnetDomain": "dietnet.example.org",
    "dbPassword": "db-secret",
    "jwtSecret": "jwt-secret",
    "adminPassword": "admin-secret",
    "smtpHost": "smtp.example.org",
    "turnstileSecretKey": "ts-secret",
}

resources = []


class Mocks(pulumi.runtime.Mocks):
    def new_resource(self, args):
        resources.append(args)
        if args.typ == "openstack:blockstorage/volume:Volume":
            return ["0123456789abcdefghijKLMN", dict(args.inputs)]
        return [args.name + "_id", dict(args.inputs)]

    def call(self, args):
        if args.token == "openstack:networking/getPort:getPort":
            ip = args.args["fixedIp"]
            return {"id": f"port-{ip}", "deviceId": f"vm-{ip}"}
        return {"id": args.token.rsplit(":", 1)[-1]}


os.environ["PULUMI_CONFIG"] = json.dumps(
    {f"{PROJECT}:{k}": v if isinstance(v, str) else json.dumps(v) for k, v in CONFIG.items()}
)
pulumi.runtime.set_mocks(Mocks(), project=PROJECT, stack="test", preview=False)

import importlib.util  # noqa: E402

# The Pulumi program is __main__.py; load it by path, after the mocks are set.
_spec = importlib.util.spec_from_file_location("pulumi_program", os.path.join(os.path.dirname(__file__), "__main__.py"))
program = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(program)


def _of(typ):
    return [r for r in resources if r.typ == typ]


@pulumi.runtime.test
def test_no_vm_or_floating_ip_is_managed():
    def check(_):
        types = {r.typ for r in resources}
        assert "openstack:compute/instance:Instance" not in types
        assert "openstack:networking/floatingIp:FloatingIp" not in types
        assert "openstack:compute/keypair:Keypair" not in types

    return program.data_volume.id.apply(check)


@pulumi.runtime.test
def test_every_port_gets_only_its_own_group():
    def check(_):
        assocs = _of("openstack:networking/portSecGroupAssociate:PortSecGroupAssociate")
        assert {a.inputs["portId"] for a in assocs} == {
            "port-192.168.52.179", "port-192.168.52.49", "port-192.168.52.162", "port-192.168.52.213"
        }
        for a in assocs:
            assert a.inputs["enforce"] is True  # strips `default`
            assert len(a.inputs["securityGroupIds"]) == 1

    return program.data_volume.id.apply(check)


@pulumi.runtime.test
def test_backends_admit_only_the_proxy_group():
    def check(_):
        rules = _of("openstack:networking/secGroupRule:SecGroupRule")
        proxy_rules = [r for r in rules if r.inputs["securityGroupId"] == "proxy-sg_id"]
        backend_rules = [r for r in rules if r.inputs["securityGroupId"] != "proxy-sg_id"]
        assert len(backend_rules) == 6  # app port + SSH, for each of 3 services
        for r in backend_rules:
            assert r.inputs["remoteGroupId"] == "proxy-sg_id"
            assert "remoteIpPrefix" not in r.inputs
        ssh = [r for r in proxy_rules if r.inputs["portRangeMin"] == 22]
        assert [r.inputs["remoteIpPrefix"] for r in ssh] == ["203.0.113.4/32"]
        ports = sorted(r.inputs["portRangeMin"] for r in backend_rules)
        assert ports == [22, 22, 22, 8000, 8001, 8443]

    return program.data_volume.id.apply(check)


@pulumi.runtime.test
def test_bootstrap_is_fully_rendered():
    def check(script):
        assert "__" not in script.replace("__pycache__", "")
        assert "TRUSTED_PROXIES=192.168.52.179/32" in script
        assert "ADMIN_PASSWORD=admin-secret" in script
        assert 'VOLUME_ID="0123456789abcdefghijKLMN"' in script
        assert "FRONTEND_URL=https://dietnet.example.org" in script

    return program.bootstrap.apply(check)


def test_rejects_world_open_ssh():
    from security_groups import create_security_groups

    class Cfg:
        def require_object(self, _):
            return ["0.0.0.0/0"]

    try:
        create_security_groups(Cfg(), {})
    except ValueError:
        return
    raise AssertionError("0.0.0.0/0 admin CIDR was accepted")
