from __future__ import annotations

from typing import Any

from django.db import transaction
from django.utils.translation import gettext as _

from apps.market_data.fx import normalize_currency
from apps.market_data.history import (
    PERSISTENT_INTERVAL_GRANULARITY,
    invalidate_instrument_chart_freshness,
)
from apps.market_data.identifier_validation import validate_instrument_identifiers
from apps.market_data.locking import instrument_identifier_lock_keys, lock_logical_keys
from apps.market_data.models import (
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    WorkspaceInstrument,
)
from apps.workspaces.models import Workspace


class CatalogWriteError(ValueError):
    """A catalog write violates an identifier or workspace rule."""

    def __init__(self, message: object) -> None:
        self.public_message = str(message)
        super().__init__(self.public_message)


class SharedCatalogConflict(CatalogWriteError):
    """The operation would modify an asset used by another workspace."""


def _instrument_metadata(item: Instrument, values: dict[str, Any]) -> None:
    metadata = dict(item.metadata or {})
    for field, legacy_field in (
        ("asset_class", "tipo"),
        ("subtype", "subtipo"),
        ("provider", "gestora"),
    ):
        if field not in values:
            continue
        value = values[field]
        metadata.pop(legacy_field, None)
        if value in (None, ""):
            metadata.pop(field, None)
        else:
            metadata[field] = str(value).strip()
    item.metadata = metadata


def _instrument_is_shared(item: Instrument, current_workspace: Workspace) -> bool:
    return bool(
        item.workspace_links.exclude(workspace=current_workspace).exists()
        or item.transactions.exclude(account__workspace=current_workspace).exists()
    )


@transaction.atomic
def create_instrument(current_workspace: Workspace, kind: str, data: dict[str, Any]) -> Instrument:
    """Create a catalog asset or link an existing one to the workspace."""
    validated = validate_instrument_identifiers(
        {"identifiers": data["identifiers"]},
        kind=kind,
        require_identity=True,
    )
    identifiers = validated["identifiers"]
    quote_currency = normalize_currency(data.get("quote_currency") or "EUR")
    lock_keys = [
        key
        for item in identifiers
        for key in instrument_identifier_lock_keys(item["scheme"], item["value"], item["venue"])
    ]
    lock_logical_keys(lock_keys)
    identities = [
        identity
        for item in identifiers
        for identity in [
            InstrumentIdentifier.objects.select_related("instrument")
            .select_for_update()
            .filter(scheme=item["scheme"], value=item["value"], venue=item["venue"])
            .first()
        ]
        if identity is not None
    ]
    instruments_by_id = {identity.instrument_id: identity.instrument for identity in identities}
    if any(item.kind != kind for item in instruments_by_id.values()):
        raise CatalogWriteError(_("The identifier already belongs to another asset type"))
    if len(instruments_by_id) > 1:
        raise CatalogWriteError(_("Instrument identifiers belong to different assets"))
    item = next(iter(instruments_by_id.values()), None)
    if item is not None:
        item = Instrument.objects.select_for_update().get(pk=item.pk)
        # The identity query above used a row lock; reload the relation after
        # locking the parent so all subsequent validation sees one snapshot.
        existing_rows = list(
            InstrumentIdentifier.objects.select_for_update().filter(instrument=item).order_by("id")
        )
    else:
        existing_rows = []
    if item is not None and (
        item.workspace_links.filter(workspace=current_workspace).exists()
        or item.transactions.filter(account__workspace=current_workspace).exists()
    ):
        raise CatalogWriteError(_("The asset is already configured"))
    shared = item is not None and _instrument_is_shared(item, current_workspace)
    if shared:
        known = {(row.scheme, row.value, row.venue) for row in existing_rows}
        submitted = {(row["scheme"], row["value"], row["venue"]) for row in identifiers}
        if not submitted <= known:
            raise SharedCatalogConflict(_("The shared catalog asset cannot be changed"))
    # Any new identifier must not already belong to another catalog item.  The
    # database constraint remains the final race-safe guard.
    for row in identifiers:
        owner = (
            InstrumentIdentifier.objects.select_for_update()
            .filter(scheme=row["scheme"], value=row["value"], venue=row["venue"])
            .exclude(instrument=item)
            .exists()
        )
        if owner:
            raise CatalogWriteError(_("The identifier already belongs to another asset"))
    existing_keys = {(row.scheme, row.value, row.venue) for row in existing_rows}
    existing_slots = {(row.scheme, row.venue): row for row in existing_rows}
    if item is not None:
        validate_instrument_identifiers(
            {"identifiers": [_identifier_payload(row) for row in existing_rows]},
            kind=kind,
            require_identity=True,
            allow_fund_blank_yahoo=True,
        )
    if item is not None and not shared:
        for row in identifiers:
            existing = existing_slots.get((row["scheme"], row["venue"]))
            if existing is not None and existing.value != row["value"]:
                raise CatalogWriteError(_("An existing instrument identifier cannot be changed"))
            if (
                row["is_primary"]
                and existing is None
                and any(
                    current.scheme == row["scheme"] and current.is_primary
                    for current in existing_rows
                )
            ):
                raise CatalogWriteError(_("Only one primary identifier per scheme is supported"))
    if item is None:
        item = Instrument.objects.create(
            kind=kind,
            name=data["name"].strip(),
            quote_currency=quote_currency,
            is_active=data.get("is_active", True),
        )
        _instrument_metadata(item, data)
        item.save(update_fields=("metadata", "updated_at"))
    elif not shared:
        item.name = data["name"].strip()
        item.quote_currency = quote_currency
        item.is_active = data.get("is_active", item.is_active)
        _instrument_metadata(item, data)
        item.save()
    if not shared:
        for row in identifiers:
            key = (row["scheme"], row["value"], row["venue"])
            if key not in existing_keys:
                InstrumentIdentifier.objects.create(instrument=item, **row)
    WorkspaceInstrument.objects.get_or_create(workspace=current_workspace, instrument=item)
    return Instrument.objects.prefetch_related("identifiers").get(pk=item.pk)


def _identifier_payload(item: InstrumentIdentifier) -> dict[str, Any]:
    return {
        "scheme": item.scheme,
        "value": item.value,
        "venue": item.venue,
        "is_primary": item.is_primary,
    }


def _effective_instrument_identifiers(
    kind: str,
    existing: list[InstrumentIdentifier],
    submitted: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Merge a native identifier patch and validate the complete resulting set."""

    existing_rows = validate_instrument_identifiers(
        {"identifiers": [_identifier_payload(item) for item in existing]},
        kind=kind,
        require_identity=True,
        allow_fund_blank_yahoo=True,
    )["identifiers"]

    by_slot = {(row["scheme"], row["venue"]): row for row in existing_rows}
    for row in submitted:
        slot = (row["scheme"], row["venue"])
        if not row["value"]:
            # A blank Yahoo value is an explicit native clear operation for a
            # fund. It targets only this venue and never removes ISIN or other
            # importer identities.
            by_slot.pop(slot, None)
            continue
        current = by_slot.get(slot)
        if (
            current is not None
            and current["value"] != row["value"]
            and row["scheme"] != InstrumentIdentifier.Scheme.YAHOO
        ):
            raise CatalogWriteError(_("The canonical instrument identifier cannot be changed"))
        by_slot[slot] = row

    effective: list[dict[str, Any]] = validate_instrument_identifiers(
        {"identifiers": list(by_slot.values())},
        kind=kind,
        require_identity=True,
        allow_fund_blank_yahoo=True,
    )["identifiers"]
    return effective


@transaction.atomic
def update_instrument(
    current_workspace: Workspace, item: Instrument, data: dict[str, Any]
) -> Instrument:
    """Update an authorized workspace's catalog asset under catalog locks."""
    kind = item.kind
    if _instrument_is_shared(item, current_workspace):
        raise SharedCatalogConflict(_("This catalog asset is configured in another workspace"))
    identifiers = list(data.get("identifiers", []))
    existing_identifiers = list(item.identifiers.all())
    _effective_instrument_identifiers(kind, existing_identifiers, identifiers)
    quote_currency = (
        normalize_currency(data["quote_currency"]) if "quote_currency" in data else None
    )

    lock_keys = [
        key
        for row in [
            *[_identifier_payload(item) for item in existing_identifiers],
            *identifiers,
        ]
        for key in instrument_identifier_lock_keys(row["scheme"], row["value"], row["venue"])
    ]
    lock_logical_keys(lock_keys)

    # Advisory keys are acquired before any row lock. Re-read and validate the
    # locked snapshot so a concurrent importer or editor cannot invalidate the
    # no-write validation above.
    item = Instrument.objects.select_for_update().get(pk=item.pk, kind=kind)
    locked_identifiers = list(
        InstrumentIdentifier.objects.select_for_update().filter(instrument=item).order_by("id")
    )
    if _instrument_is_shared(item, current_workspace):
        raise SharedCatalogConflict(_("This catalog asset is configured in another workspace"))
    effective_identifiers = _effective_instrument_identifiers(kind, locked_identifiers, identifiers)
    for row in effective_identifiers:
        if (
            InstrumentIdentifier.objects.select_for_update()
            .filter(scheme=row["scheme"], value=row["value"], venue=row["venue"])
            .exclude(instrument=item)
            .exists()
        ):
            raise CatalogWriteError(_("The identifier already belongs to another asset"))

    # All checks have completed. From this point on, writes cannot fail due to
    # request validation or identity conflicts.
    existing_by_slot = {(row.scheme, row.venue): row for row in locked_identifiers}
    desired_by_slot = {(row["scheme"], row["venue"]): row for row in effective_identifiers}
    cleared_slots = {(row["scheme"], row["venue"]) for row in identifiers if not row["value"]}
    yahoo_changed = {
        (row.venue, row.value, row.is_primary)
        for row in locked_identifiers
        if row.scheme == InstrumentIdentifier.Scheme.YAHOO
    } != {
        (row["venue"], row["value"], row["is_primary"])
        for row in effective_identifiers
        if row["scheme"] == InstrumentIdentifier.Scheme.YAHOO
    }
    for slot, existing in existing_by_slot.items():
        desired = desired_by_slot.get(slot)
        if slot in cleared_slots:
            existing.delete()
        elif desired is not None and existing.is_primary and not desired["is_primary"]:
            existing.is_primary = False
            existing.save(update_fields=("is_primary",))
    for slot, row in desired_by_slot.items():
        existing_row = existing_by_slot.get(slot)
        if existing_row is None:
            InstrumentIdentifier.objects.create(instrument=item, **row)
        elif existing_row.value != row["value"] or existing_row.is_primary != row["is_primary"]:
            existing_row.value = row["value"]
            existing_row.is_primary = row["is_primary"]
            existing_row.save(update_fields=("value", "is_primary"))
    if yahoo_changed:
        MarketPrice.objects.filter(
            instrument=item,
            source="yahoo",
            granularity__in=tuple(PERSISTENT_INTERVAL_GRANULARITY.values()),
        ).delete()
        instrument_pk = item.pk
        transaction.on_commit(lambda: invalidate_instrument_chart_freshness((instrument_pk,)))
    if "name" in data:
        item.name = str(data["name"]).strip()
    if quote_currency is not None:
        item.quote_currency = quote_currency
    if "is_active" in data:
        item.is_active = data["is_active"]
    _instrument_metadata(item, data)
    item.save()
    return Instrument.objects.prefetch_related("identifiers").get(pk=item.pk)
