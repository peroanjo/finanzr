"""Workspace section lifecycle and placement rules."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, Q, QuerySet
from django.db.models.deletion import RestrictedError
from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.models import Account
from apps.common.models import InstallationSettings
from apps.common.section_preferences import include_new_section_in_creator_preferences
from apps.common.summary_preferences import installation_summary_sources, normalize_summary_sources
from apps.real_estate.models import RealEstateInvestment
from apps.transactions.models import Transaction

from .models import AssetShare, Workspace, WorkspaceMembership, WorkspaceSection
from .section_compatibility import importer_instrument_kind, validate_traded_account
from .section_templates import (
    CLASSIC_SECTIONS,
    SECTION_TEMPLATES,
    STARTER_KITS,
    ClassicSection,
    PatrimonyBucket,
    SectionEngine,
    SectionTemplate,
    validate_section_config,
)


class SectionPermissionDenied(Exception):
    """The actor is not an owner of the section's workspace."""


class SectionNotEmptyError(Exception):
    """The section still contains owned or shared resources."""


class SectionIncompatibleError(Exception):
    """The requested destination cannot hold the resource."""


class SectionArchivedError(Exception):
    """The archived destination cannot receive resources."""


class UnknownTemplateError(Exception):
    """The requested section template or starter kit does not exist."""


def _lock_owned_workspace(actor: WorkspaceMembership, workspace_id: UUID) -> Workspace:
    if actor.workspace_id != workspace_id or actor.role != WorkspaceMembership.Role.OWNER:
        raise SectionPermissionDenied
    workspace = Workspace.objects.select_for_update().get(pk=workspace_id)
    if not workspace.memberships.filter(
        pk=actor.pk, user_id=actor.user_id, role=WorkspaceMembership.Role.OWNER
    ).exists():
        raise SectionPermissionDenied
    return workspace


def _editable_section(actor: WorkspaceMembership, section: WorkspaceSection) -> WorkspaceSection:
    workspace = _lock_owned_workspace(actor, section.workspace_id)
    current = workspace.sections.filter(pk=section.pk).first()
    if current is None:
        raise SectionPermissionDenied
    return current


def _unique_slug(workspace: Workspace, value: str, *, exclude: UUID | None = None) -> str:
    base = slugify(value)[:80].rstrip("-") or "section"
    sections = workspace.sections.exclude(pk=exclude) if exclude else workspace.sections.all()
    slug = base
    suffix = 2
    while sections.filter(slug=slug).exists():
        ending = f"-{suffix}"
        slug = f"{base[: 80 - len(ending)].rstrip('-')}{ending}"
        suffix += 1
    return slug


def _template_for(key: str) -> SectionTemplate | None:
    if not key:
        return None
    try:
        return SECTION_TEMPLATES[key]
    except KeyError:
        raise UnknownTemplateError(key) from None


def _installation_language() -> str:
    return (
        InstallationSettings.objects.values_list("default_language", flat=True).first()
        or InstallationSettings.Language.SPANISH
    )


@transaction.atomic
def create_section(
    actor: WorkspaceMembership,
    *,
    name: str | None = None,
    engine: str | None = None,
    template_key: str = "",
    slug: str | None = None,
    patrimony_bucket: str | None = None,
    icon: str = "",
    color: str = "",
    include_in_net_worth: bool | None = None,
    include_in_portfolio: bool | None = None,
    config: Mapping[str, Any] | None = None,
    language: str | None = None,
) -> WorkspaceSection:
    workspace = _lock_owned_workspace(actor, actor.workspace_id)
    template = _template_for(template_key)
    if template:
        if engine is not None and engine != template.engine:
            raise SectionIncompatibleError("The engine must match the section template")
        engine = template.engine
        if name is None:
            locale = language or actor.user.language or _installation_language()
            name = template.labels.get(locale, template.labels["en"])
        if patrimony_bucket is None:
            patrimony_bucket = template.patrimony_bucket
        if include_in_net_worth is None:
            include_in_net_worth = template.include_in_net_worth
        if include_in_portfolio is None:
            include_in_portfolio = template.include_in_portfolio
    last_order = workspace.sections.aggregate(last=Max("sort_order"))["last"]
    section = WorkspaceSection(
        workspace=workspace,
        name=(name or "").strip(),
        slug=_unique_slug(workspace, slug if slug is not None else name or ""),
        engine=engine or "",
        template_key=template_key,
        patrimony_bucket=patrimony_bucket
        if patrimony_bucket is not None
        else PatrimonyBucket.INVESTED,
        icon=icon,
        color=color,
        sort_order=0 if last_order is None else last_order + 1,
        include_in_net_worth=True if include_in_net_worth is None else include_in_net_worth,
        include_in_portfolio=False if include_in_portfolio is None else include_in_portfolio,
        config={**(template.config if template else {}), **(config or {})},
    )
    section.full_clean()
    section.save()
    include_new_section_in_creator_preferences(actor.user, section)
    return section


@transaction.atomic
def update_section(
    actor: WorkspaceMembership,
    section: WorkspaceSection,
    *,
    name: str | None = None,
    slug: str | None = None,
    engine: str | None = None,
    patrimony_bucket: str | None = None,
    icon: str | None = None,
    color: str | None = None,
    include_in_net_worth: bool | None = None,
    include_in_portfolio: bool | None = None,
    config: Mapping[str, Any] | None = None,
) -> WorkspaceSection:
    current = _editable_section(actor, section)
    previous_config = current.config
    if engine is not None and engine != current.engine:
        raise SectionIncompatibleError("The section engine cannot be changed")
    changes = {
        "name": name.strip() if name is not None else None,
        "slug": _unique_slug(current.workspace, slug, exclude=current.id)
        if slug is not None
        else None,
        "patrimony_bucket": patrimony_bucket,
        "icon": icon,
        "color": color,
        "include_in_net_worth": include_in_net_worth,
        "include_in_portfolio": include_in_portfolio,
        "config": dict(config) if config is not None else None,
    }
    for field, value in changes.items():
        if value is not None:
            setattr(current, field, value)
    current.full_clean()
    if config is not None and current.engine == SectionEngine.TRADED_PORTFOLIO:
        removed = set(previous_config["allowed_instrument_kinds"]).difference(
            current.config["allowed_instrument_kinds"]
        )
        if removed:
            visible_ids = Account.objects.filter(
                Q(section=current) | Q(shares__target_section=current)
            ).values("pk")
            accounts = (
                Account.objects.filter(pk__in=visible_ids)
                .order_by("pk")
                .select_for_update(no_key=True, of=("self",))
            )
            for account in accounts:
                _require_traded_compatibility(account, current)
    current.save()
    return current


@transaction.atomic
def reorder_sections(
    actor: WorkspaceMembership, section_ids: Sequence[UUID]
) -> list[WorkspaceSection]:
    workspace = _lock_owned_workspace(actor, actor.workspace_id)
    current = {section.id: section for section in workspace.sections.all()}
    requested = set(section_ids)
    if len(requested) != len(section_ids):
        raise ValidationError("Section order cannot contain duplicate IDs")
    if requested.difference(current):
        raise SectionPermissionDenied
    ordered = [current[section_id] for section_id in section_ids]
    ordered.extend(section for section in current.values() if section.id not in requested)
    now = timezone.now()
    for index, section in enumerate(ordered):
        section.sort_order = index
        section.updated_at = now
    WorkspaceSection.objects.bulk_update(ordered, ("sort_order", "updated_at"))
    return ordered


@transaction.atomic
def archive_section(actor: WorkspaceMembership, section: WorkspaceSection) -> WorkspaceSection:
    current = _editable_section(actor, section)
    if current.archived_at is None:
        current.archived_at = timezone.now()
        current.save(update_fields=("archived_at", "updated_at"))
    return current


@transaction.atomic
def unarchive_section(actor: WorkspaceMembership, section: WorkspaceSection) -> WorkspaceSection:
    current = _editable_section(actor, section)
    if current.archived_at is not None:
        current.archived_at = None
        current.save(update_fields=("archived_at", "updated_at"))
    return current


@transaction.atomic
def delete_section(actor: WorkspaceMembership, section: WorkspaceSection) -> None:
    current = _editable_section(actor, section)
    try:
        current.delete()
    except RestrictedError as exc:
        raise SectionNotEmptyError("The section still contains resources") from exc


def _require_traded_compatibility(account: Account, section: WorkspaceSection) -> None:
    try:
        validate_traded_account(account, section.config)
    except ValidationError as exc:
        raise SectionIncompatibleError(exc.messages[0]) from exc


def _move_destination(
    actor: WorkspaceMembership, section: WorkspaceSection, resource_workspace_id: UUID
) -> WorkspaceSection:
    target = _editable_section(actor, section)
    if target.workspace_id != resource_workspace_id:
        raise SectionIncompatibleError("Resources must stay in their owning workspace")
    if target.archived_at is not None:
        raise SectionArchivedError
    return target


@transaction.atomic
def move_account_to_section(
    actor: WorkspaceMembership, account: Account, section: WorkspaceSection
) -> Account:
    target = _move_destination(actor, section, account.workspace_id)
    current = (
        Account.objects.select_for_update()
        .filter(pk=account.pk, workspace_id=target.workspace_id)
        .first()
    )
    if current is None or current.section_engine != target.engine:
        raise SectionIncompatibleError("The account cannot be moved to this section")
    current.section = target
    try:
        current.save(update_fields=("section", "updated_at"))
    except ValidationError as exc:
        raise SectionIncompatibleError(exc.messages[0]) from exc
    return current


@transaction.atomic
def move_real_estate_to_section(
    actor: WorkspaceMembership, investment: RealEstateInvestment, section: WorkspaceSection
) -> RealEstateInvestment:
    target = _move_destination(actor, section, investment.workspace_id)
    current = (
        RealEstateInvestment.objects.select_for_update()
        .filter(pk=investment.pk, workspace_id=target.workspace_id)
        .first()
    )
    if current is None or target.engine != SectionEngine.CASHFLOW_PROJECTS:
        raise SectionIncompatibleError("The project cannot be moved to this section")
    current.section = target
    current.save(update_fields=("section", "updated_at"))
    return current


@transaction.atomic
def apply_starter_kit(
    actor: WorkspaceMembership, kit_key: str | None = None, *, language: str | None = None
) -> list[WorkspaceSection]:
    workspace = _lock_owned_workspace(actor, actor.workspace_id)
    if kit_key is None:
        kit_key = InstallationSettings.load().default_starter_kit
    try:
        kit = STARTER_KITS[kit_key]
    except KeyError:
        raise UnknownTemplateError(kit_key) from None
    existing = set(workspace.sections.values_list("template_key", flat=True))
    classic_slugs = {slot.template_key: slot.slug for slot in CLASSIC_SECTIONS.values()}
    return [
        create_section(
            actor,
            template_key=key,
            slug=classic_slugs[key] if kit_key == "classic" else None,
            language=language,
        )
        for key in kit.template_keys
        if key not in existing
    ]


def section_for_legacy_creation(workspace: Workspace, kind: str) -> WorkspaceSection | None:
    """Use the same classic templates that resolve legacy Overview preferences."""
    Workspace.objects.select_for_update(no_key=True).get(pk=workspace.pk)
    slot = CLASSIC_SECTIONS[kind]
    template = SECTION_TEMPLATES[slot.template_key]
    candidates = _compatible_classic_sections(workspace, slot)
    if template.engine == SectionEngine.BALANCE_ACCOUNTS:
        return next(
            (
                section
                for section in candidates
                if section.patrimony_bucket == template.patrimony_bucket
            ),
            None,
        )
    return next(candidates, None)


def _compatible_classic_sections(
    workspace: Workspace, slot: ClassicSection, required_kinds: set[str] | None = None
) -> Iterator[WorkspaceSection]:
    template = SECTION_TEMPLATES[slot.template_key]
    if required_kinds is None:
        required_kinds = set(template.config.get("allowed_instrument_kinds", []))
    candidates = workspace.sections.filter(
        engine=template.engine, template_key=slot.template_key, archived_at__isnull=True
    ).order_by("sort_order", "created_at", "id")
    for section in candidates:
        try:
            config = validate_section_config(section.engine, section.config)
        except ValidationError:
            continue
        if required_kinds.issubset(config.get("allowed_instrument_kinds", [])):
            yield section


def classic_section_ids_by_source(workspace: Workspace) -> dict[str, list[str]]:
    occupied_ids = {
        *workspace.accounts.order_by().values_list("section_id", flat=True).distinct(),
        *workspace.real_estate_investments.order_by()
        .values_list("section_id", flat=True)
        .distinct(),
        *workspace.asset_shares.order_by().values_list("target_section_id", flat=True).distinct(),
    }
    by_source = {}
    for slot in CLASSIC_SECTIONS.values():
        sections = list(_compatible_classic_sections(workspace, slot))
        if sections:
            # A backfill may add a wider section alongside the original classic section.
            occupied = [str(section.pk) for section in sections if section.pk in occupied_ids]
            by_source[slot.summary_source] = occupied or [str(sections[0].pk)]
    return by_source


def unplaced_legacy_sources(workspace: Workspace) -> set[str]:
    shares = workspace.asset_shares.filter(target_section__isnull=True)
    kinds = {
        *workspace.accounts.filter(section__isnull=True).values_list("kind", flat=True),
        *shares.values_list("account__kind", flat=True),
    }
    if (
        workspace.real_estate_investments.filter(section__isnull=True).exists()
        or shares.filter(real_estate__isnull=False).exists()
    ):
        kinds.add("crowdfunding")
    return {slot.summary_source for kind, slot in CLASSIC_SECTIONS.items() if kind in kinds}


def _traded_backfill_requirements(
    accounts: QuerySet[Account], shares: QuerySet[AssetShare]
) -> tuple[set[str], set[UUID]]:
    candidates = Account.objects.filter(
        Q(pk__in=accounts.values("pk")) | Q(pk__in=shares.values("account_id"))
    )
    required_kinds: set[str] = set()
    skipped: set[UUID] = set()
    for pk, slug in candidates.values_list("pk", "importer_slug"):
        try:
            importer_kind = importer_instrument_kind(slug)
        except ValidationError:
            # Keep accounts with an unavailable importer unplaced until it is corrected.
            skipped.add(pk)
        else:
            if importer_kind is not None:
                required_kinds.add(importer_kind)
    required_kinds.update(
        Transaction.objects.filter(account__in=candidates.exclude(pk__in=skipped))
        .order_by()
        .values_list("instrument__kind", flat=True)
        .distinct()
    )
    return required_kinds, skipped


def _classic_section(
    workspace: Workspace,
    slot: ClassicSection,
    *,
    language: str,
    default_sources: list[str],
    has_unplaced_resources: bool,
    required_kinds: set[str],
) -> WorkspaceSection | None:
    template = SECTION_TEMPLATES[slot.template_key]
    section = next(_compatible_classic_sections(workspace, slot, required_kinds), None)
    if section is not None or not has_unplaced_resources:
        return section
    last_order = workspace.sections.aggregate(last=Max("sort_order"))["last"]
    config = dict(template.config)
    if template.engine == SectionEngine.TRADED_PORTFOLIO:
        kinds = config["allowed_instrument_kinds"]
        config["allowed_instrument_kinds"] = [*kinds, *sorted(required_kinds.difference(kinds))]
    return WorkspaceSection.objects.create(
        workspace=workspace,
        slug=_unique_slug(workspace, slot.slug),
        name=template.labels.get(language, template.labels["en"]),
        engine=template.engine,
        template_key=slot.template_key,
        patrimony_bucket=template.patrimony_bucket,
        sort_order=0 if last_order is None else last_order + 1,
        include_in_net_worth=slot.summary_source in default_sources,
        include_in_portfolio=template.include_in_portfolio,
        config=config,
    )


@transaction.atomic
def backfill_workspace_sections(workspace: Workspace, language: str | None = None) -> None:
    """Assign still-unplaced legacy resources and convert legacy overview selections."""
    workspace = Workspace.objects.select_for_update(no_key=True).get(pk=workspace.pk)
    installation = InstallationSettings.objects.first()
    locale = language or (installation.default_language if installation else "es-ES")
    default_sources = installation_summary_sources(installation)

    unplaced_accounts = workspace.accounts.filter(section__isnull=True)
    unplaced_projects = workspace.real_estate_investments.filter(section__isnull=True)
    unplaced_shares = AssetShare.objects.filter(target=workspace, target_section__isnull=True)
    # Keep transaction writes from changing the required instrument kinds during placement.
    account_ids = list(
        Account.objects.filter(
            Q(pk__in=unplaced_accounts.values("pk"))
            | Q(pk__in=unplaced_shares.values("account_id"))
        )
        .select_for_update(no_key=True)
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    unplaced_accounts = unplaced_accounts.filter(pk__in=account_ids)
    legacy_accounts = Account.objects.filter(pk__in=account_ids, section__isnull=True)
    for mode, kinds in (
        (Account.TrackingMode.BALANCE, (Account.Kind.SAVINGS, Account.Kind.MANUAL_INVESTMENT)),
        (
            Account.TrackingMode.TRADED,
            (Account.Kind.FUNDS, Account.Kind.STOCKS, Account.Kind.CRYPTO),
        ),
    ):
        legacy_accounts.filter(kind__in=kinds).exclude(tracking_mode=mode).update(
            tracking_mode=mode
        )

    for kind, slot in CLASSIC_SECTIONS.items():
        template = SECTION_TEMPLATES[slot.template_key]
        accounts = unplaced_accounts.filter(kind=kind)
        projects = unplaced_projects if kind == "crowdfunding" else unplaced_projects.none()
        shares = (
            unplaced_shares.filter(real_estate__isnull=False)
            if kind == "crowdfunding"
            else unplaced_shares.filter(account__kind=kind, account_id__in=account_ids)
        )
        required_kinds = set(template.config.get("allowed_instrument_kinds", []))
        if template.engine == SectionEngine.TRADED_PORTFOLIO:
            shares = shares.filter(account__tracking_mode=Account.TrackingMode.TRADED)
            extra_kinds, skipped = _traded_backfill_requirements(accounts, shares)
            required_kinds.update(extra_kinds)
            accounts = accounts.exclude(pk__in=skipped)
            shares = shares.exclude(account_id__in=skipped)
        elif template.engine == SectionEngine.BALANCE_ACCOUNTS:
            shares = shares.filter(account__tracking_mode=Account.TrackingMode.BALANCE)
        section = _classic_section(
            workspace,
            slot,
            language=locale,
            default_sources=default_sources,
            has_unplaced_resources=accounts.exists() or projects.exists() or shares.exists(),
            required_kinds=required_kinds,
        )
        if section is not None:
            accounts.update(section=section)
            projects.update(section=section)
            shares.update(target_section=section)

    by_source = classic_section_ids_by_source(workspace)
    for preference in workspace.summary_preferences.filter(uses_section_ids=False):
        try:
            sources = normalize_summary_sources(preference.included_sources)
        except ValidationError:
            sources = default_sources
        preference.included_section_ids = [
            section_id for key in sources for section_id in by_source.get(key, [])
        ]
        preference.include_manual_assets = "manual_assets" in sources
        preference.uses_section_ids = True
        preference.save(
            update_fields=("included_section_ids", "include_manual_assets", "uses_section_ids")
        )
