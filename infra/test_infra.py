"""Offline check of the Pulumi program with mocked OpenStack (no credentials, no CLI):
    cd infra && python -m pytest -q test_infra.py
Asserts the security properties DEPLOYMENT.md relies on."""
import asyncio
import json
import os

import pulumi

PROJECT = "dietnet-platform"
CONFIG = {
    "networkName": "net",
    "proxyIp": "192.168.52.179",
    "services": {
        "fivex": {"ip": "192.168.52.41", "port": 80, "label": "FiveX", "ruleDescription": "HTTP from reverse proxy"},
        "dietnet": {"ip": "192.168.52.49", "port": 8443, "label": "DietNet", "ruleDescription": "HTTPS from reverse proxy"},
    },
    "adminSshCidrs": [{"cidr": "203.0.113.4/32", "description": "admin"}],
    "importIds": {"web-public": "sg-existing-web", "dietnet-data": "vol-existing"},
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
        # An adopted resource keeps its existing ID (resource_id = the import ID).
        return [args.resource_id or args.name + "_id", dict(args.inputs)]

    def call(self, args):
        if args.token == "openstack:networking/getPort:getPort":
            ip = args.args["fixedIp"]
            return {"id": f"port-{ip}", "deviceId": f"vm-{ip}"}
        return {"id": args.token.rsplit(":", 1)[-1]}


os.environ["PULUMI_CONFIG"] = json.dumps(
    {f"{PROJECT}:{k}": v if isinstance(v, str) else json.dumps(v) for k, v in CONFIG.items()}
)
# Python >= 3.12 no longer creates a default event loop; Pulumi's mocks need one.
asyncio.set_event_loop(asyncio.new_event_loop())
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

    return program.volume.id.apply(check)


def _check(fn):
    return program.volume.id.apply(lambda _: fn())


@pulumi.runtime.test
def test_each_port_gets_exactly_its_role_groups():
    def check():
        assocs = {a.inputs["portId"]: a.inputs for a in _of("openstack:networking/portSecGroupAssociate:PortSecGroupAssociate")}
        assert set(assocs) == {"port-192.168.52.179", "port-192.168.52.41", "port-192.168.52.49"}
        assert all(a["enforce"] is True for a in assocs.values())  # strips `default`
        assert assocs["port-192.168.52.179"]["securityGroupIds"] == ["sg-existing-web", "admin-ssh-public_id"]
        assert assocs["port-192.168.52.41"]["securityGroupIds"] == ["app-fivex_id", "admin-ssh-private_id"]
        assert assocs["port-192.168.52.49"]["securityGroupIds"] == ["app-dietnet_id", "admin-ssh-private_id"]

    return _check(check)


@pulumi.runtime.test
def test_backends_admit_only_the_proxy():
    def check():
        rules = {r.name: r.inputs for r in _of("openstack:networking/secGroupRule:SecGroupRule")}
        for name in ("admin-ssh-private-22", "app-fivex-80", "app-dietnet-8443"):
            assert rules[name]["remoteIpPrefix"] == "192.168.52.179/32"
        assert rules["app-dietnet-8443"]["portRangeMin"] == 8443
        assert rules["admin-ssh-public-203.0.113.4/32"]["remoteIpPrefix"] == "203.0.113.4/32"
        assert all("remoteGroupId" not in r for r in rules.values())  # no group admits its own members

    return _check(check)


@pulumi.runtime.test
def test_existing_resources_are_adopted_and_protected():
    def check():
        by_name = {r.name: r for r in resources}
        assert by_name["web-public"].resource_id == "sg-existing-web"  # adopted, not created
        vol = by_name["dietnet-data"]
        assert vol.inputs["volumeType"] == "rbd1"
        (att,) = _of("openstack:compute/volumeAttach:VolumeAttach")
        assert att.inputs["instanceId"] == "vm-192.168.52.49"

    return _check(check)


@pulumi.runtime.test
def test_bootstrap_is_fully_rendered():
    def check(script):
        assert "__" not in script.replace("__pycache__", "")
        assert "TRUSTED_PROXIES=192.168.52.179/32" in script
        assert "ADMIN_PASSWORD=admin-secret" in script
        assert 'VOLUME_ID="vol-existing"' in script
        assert "cryptsetup luksFormat" in script
        assert "FRONTEND_URL=https://dietnet.example.org" in script

    return program.bootstrap.apply(check)


def test_placeholder_secret_makes_bootstrap_refuse():
    from compute import _refuse_placeholders

    assert _refuse_placeholders({"smtp_host": "smtp.x", "db_password": "p"}) is None
    script = _refuse_placeholders({"smtp_host": "TBD", "turnstile_secret": "TBD"})
    assert script.startswith("#!/bin/bash") and "exit 1" in script and "smtp_host turnstile_secret" in script


def test_rejects_world_open_ssh():
    from security_groups import create_security_groups

    class Cfg:
        def get_object(self, _):
            return {}

        def require_object(self, _):
            return [{"cidr": "0.0.0.0/0"}]

    try:
        create_security_groups(Cfg(), "192.168.52.179", {})
    except ValueError:
        return
    raise AssertionError("0.0.0.0/0 admin CIDR was accepted")
