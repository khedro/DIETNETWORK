"""Offline check of the Pulumi program with mocked OpenStack (no credentials, no CLI):
    cd infra && python -m pytest -q test_infra.py
Asserts the security properties DEPLOYMENT.md relies on."""
import asyncio
import json
import os

import pulumi

PROJECT = "dietnet-platform"
CONFIG = {
    "proxyIp": "192.168.52.179",
    "dietnetIp": "192.168.52.49",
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
        if args.token == "openstack:networking/getSecGroup:getSecGroup":
            return {"id": "sg-" + args.args["name"]}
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

    return program.data_volume.id.apply(check)


@pulumi.runtime.test
def test_only_dietnet_port_gets_the_infra_teams_groups():
    def check(_):
        assert not _of("openstack:networking/secGroup:SecGroup")  # creates no group
        assert not _of("openstack:networking/secGroupRule:SecGroupRule")
        assocs = _of("openstack:networking/portSecGroupAssociate:PortSecGroupAssociate")
        assert len(assocs) == 1  # proxy, FiveX, Metabolomics untouched
        a = assocs[0].inputs
        assert a["portId"] == "port-192.168.52.49"
        assert a["enforce"] is True  # strips `default`
        assert a["securityGroupIds"] == ["sg-admin-ssh-private", "sg-app-dietnet"]

    return program.data_volume.id.apply(check)


@pulumi.runtime.test
def test_volume_attached_to_dietnet_vm():
    def check(_):
        (att,) = _of("openstack:compute/volumeAttach:VolumeAttach")
        assert att.inputs["instanceId"] == "vm-192.168.52.49"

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
