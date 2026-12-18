"""DietNet's data volume (uploads/results + Postgres). It already exists (`dietnet-data`,
created by the first deploy); `importIds` adopts it, and protect=True means Pulumi can
never delete it.

Arbutus offers no encrypted volume type (`openstack volume type list`: rbd1,
high_performance), so the data is encrypted inside the VM with LUKS by the bootstrap
(cloud-init/user_data.sh.tmpl). The description below is kept as the live volume has it,
because an import must match exactly; LUKS makes it true."""
import pulumi
import pulumi_openstack as openstack


def data_volume(config: pulumi.Config, instance_id: str):
    ids = config.get_object("importIds") or {}
    volume = openstack.blockstorage.Volume(
        "dietnet-data",
        name="dietnet-data",
        description="Encrypted volume: per-user uploads/results + Postgres data (30-day retention)",
        size=config.get_int("volumeSizeGb") or 50,
        volume_type=config.get("volumeType") or "rbd1",
        opts=pulumi.ResourceOptions(import_=ids.get("dietnet-data"), protect=True),
    )
    openstack.compute.VolumeAttach(
        "dietnet-data-attach",
        instance_id=instance_id,
        volume_id=volume.id,
        opts=pulumi.ResourceOptions(import_=ids.get("dietnet-data-attach")),
    )
    return volume
