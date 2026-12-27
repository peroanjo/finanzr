from django.db import models, router


def placement_for_update[PlacedModel: models.Model](
    instance: PlacedModel,
    using: str | None,
    update_fields: set[str] | None,
    *placement_fields: str,
) -> PlacedModel:
    """Build the placement Django will persist on a partial update."""
    if update_fields is None:
        return instance
    alias = using or router.db_for_write(type(instance), instance=instance)
    persisted = (
        type(instance)._base_manager.using(alias).only(*placement_fields).filter(pk=instance.pk)
    ).first()
    if persisted is None:
        return instance
    for field in instance._meta.concrete_fields:
        if field.name in placement_fields and (
            field.name in update_fields or field.attname in update_fields
        ):
            setattr(persisted, field.attname, getattr(instance, field.attname))
    return persisted
