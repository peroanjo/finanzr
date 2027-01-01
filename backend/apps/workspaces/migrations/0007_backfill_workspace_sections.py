from typing import Any

from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.models import Max, Q

# Freeze the classic catalog and legacy source ordering at the time of this migration.
_CLASSIC = (
    (
        "savings",
        "savings",
        "savings",
        "savings",
        "Savings",
        "Ahorro",
        "balance_accounts",
        "liquid",
        False,
        {"terminology_preset": "savings", "allow_contributions": True, "default_subtype": ""},
    ),
    (
        "manual_investment",
        "manual_investments",
        "manual-investment",
        "investment_accounts",
        "Investment accounts",
        "Cuentas de inversión",
        "balance_accounts",
        "invested",
        False,
        {"terminology_preset": "investment", "allow_contributions": True, "default_subtype": ""},
    ),
    (
        "funds",
        "funds",
        "funds",
        "funds",
        "Funds",
        "Fondos",
        "traded_portfolio",
        "invested",
        True,
        {
            "terminology_preset": "funds",
            "allowed_instrument_kinds": ["fund"],
            "enable_transfers": True,
            "enable_splits": False,
            "enable_savebacks": False,
            "enable_candlesticks": False,
        },
    ),
    (
        "stocks",
        "stocks",
        "stocks",
        "stocks_etfs",
        "Stocks and ETFs",
        "Acciones y ETF",
        "traded_portfolio",
        "invested",
        True,
        {
            "terminology_preset": "stocks",
            "allowed_instrument_kinds": ["stock", "etf"],
            "enable_transfers": False,
            "enable_splits": True,
            "enable_savebacks": True,
            "enable_candlesticks": True,
        },
    ),
    (
        "crypto",
        "crypto",
        "crypto",
        "crypto",
        "Crypto",
        "Cripto",
        "traded_portfolio",
        "invested",
        True,
        {
            "terminology_preset": "crypto",
            "allowed_instrument_kinds": ["crypto"],
            "enable_transfers": False,
            "enable_splits": False,
            "enable_savebacks": False,
            "enable_candlesticks": True,
        },
    ),
    (
        "crowdfunding",
        "crowdfunding",
        "crowdfunding",
        "real_estate_crowdfunding",
        "Real estate crowdfunding",
        "Crowdfunding inmobiliario",
        "cashflow_projects",
        "invested",
        True,
        {"terminology_preset": "crowdfunding", "default_tax_rate": None},
    ),
)
_DEFAULT_SOURCES = ("savings", "manual_investments", "crowdfunding")
_IMPORTER_KINDS = {"fund_broker": "fund", "trade_republic": "stock", "kraken_spot": "crypto"}
_SOURCE_KEYS = (
    "savings",
    "manual_investments",
    "funds",
    "stocks",
    "crypto",
    "crowdfunding",
    "manual_assets",
)
_SECTION_FOREIGN_KEYS = (
    ("accounts_account", "account_section_workspace_fk", "workspace_id", "section_id"),
    (
        "real_estate_realestateinvestment",
        "project_section_workspace_fk",
        "workspace_id",
        "section_id",
    ),
    (
        "workspaces_assetshare",
        "share_section_workspace_fk",
        "target_id",
        "target_section_id",
    ),
)


def add_section_foreign_keys(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    if schema_editor.connection.vendor != "postgresql":
        return
    for table, constraint, workspace, section in _SECTION_FOREIGN_KEYS:
        schema_editor.execute(
            f"ALTER TABLE {table} ADD CONSTRAINT {constraint} "
            f"FOREIGN KEY ({workspace}, {section}) "
            "REFERENCES workspaces_workspacesection (workspace_id, id) "
            "DEFERRABLE INITIALLY DEFERRED"
        )


def remove_section_foreign_keys(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    if schema_editor.connection.vendor != "postgresql":
        return
    for table, constraint, _, _ in _SECTION_FOREIGN_KEYS:
        schema_editor.execute(f"ALTER TABLE {table} DROP CONSTRAINT {constraint}")


def _normalize_sources(value: Any) -> list[str] | None:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or item not in _SOURCE_KEYS for item in value
    ):
        return None
    return [key for key in _SOURCE_KEYS if key in value]


def _compatible_config(config: Any, required_kinds: set[str]) -> bool:
    if not isinstance(config, dict):
        return False
    if not required_kinds:
        return True
    kinds = config.get("allowed_instrument_kinds")
    return (
        isinstance(kinds, list)
        and all(isinstance(kind, str) and kind in ("stock", "etf", "fund", "crypto") for kind in kinds)
        and required_kinds.issubset(kinds)
    )


def backfill_sections(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    db = schema_editor.connection.alias
    Workspace = apps.get_model("workspaces", "Workspace")
    WorkspaceSection = apps.get_model("workspaces", "WorkspaceSection")
    AssetShare = apps.get_model("workspaces", "AssetShare")
    Account = apps.get_model("accounts", "Account")
    Transaction = apps.get_model("transactions", "Transaction")
    RealEstateInvestment = apps.get_model("real_estate", "RealEstateInvestment")
    InstallationSettings = apps.get_model("common", "InstallationSettings")
    SummaryPreference = apps.get_model("common", "SummaryPreference")

    installation = InstallationSettings.objects.using(db).first()
    language = installation.default_language if installation else "es-ES"
    default_sources = (
        _normalize_sources(installation.default_summary_sources) if installation else None
    )
    if default_sources is None:
        default_sources = list(_DEFAULT_SOURCES)

    unplaced_accounts = Account.objects.using(db).filter(section__isnull=True)
    for mode, kinds in (
        ("balance", ("savings", "manual_investment")),
        ("traded", ("funds", "stocks", "crypto")),
    ):
        unplaced_accounts.filter(kind__in=kinds).exclude(tracking_mode=mode).update(
            tracking_mode=mode
        )

    for workspace in Workspace.objects.using(db).iterator():
        sections = WorkspaceSection.objects.using(db).filter(workspace_id=workspace.pk)
        accounts = unplaced_accounts.filter(workspace_id=workspace.pk)
        projects = RealEstateInvestment.objects.using(db).filter(
            workspace_id=workspace.pk, section__isnull=True
        )
        shares = AssetShare.objects.using(db).filter(
            target_id=workspace.pk, target_section__isnull=True
        )
        by_source: dict[str, str] = {}
        for (
            kind,
            source,
            base_slug,
            template,
            en,
            es,
            engine,
            bucket,
            portfolio,
            config,
        ) in _CLASSIC:
            account_rows = accounts.filter(kind=kind)
            project_rows = projects if kind == "crowdfunding" else projects.none()
            share_rows = (
                shares.filter(real_estate__isnull=False)
                if kind == "crowdfunding"
                else shares.filter(account__kind=kind)
            )
            required_kinds = set(config.get("allowed_instrument_kinds", ()))
            if engine == "traded_portfolio":
                share_rows = share_rows.filter(account__tracking_mode="traded")
                traded_accounts = Account.objects.using(db).filter(
                    Q(pk__in=account_rows.values("pk")) | Q(pk__in=share_rows.values("account_id"))
                )
                skipped = traded_accounts.exclude(importer_slug__in=("", *_IMPORTER_KINDS))
                account_rows = account_rows.exclude(pk__in=skipped.values("pk"))
                share_rows = share_rows.exclude(account_id__in=skipped.values("pk"))
                traded_accounts = traded_accounts.exclude(pk__in=skipped.values("pk"))
                importer_slugs = traded_accounts.order_by().values_list("importer_slug", flat=True)
                required_kinds.update(_IMPORTER_KINDS[slug] for slug in importer_slugs if slug)
                required_kinds.update(
                    Transaction.objects.using(db)
                    .filter(account__in=traded_accounts)
                    .order_by()
                    .values_list("instrument__kind", flat=True)
                    .distinct()
                )
            elif engine == "balance_accounts":
                share_rows = share_rows.filter(account__tracking_mode="balance")
            candidates = sections.filter(
                engine=engine, template_key=template, archived_at__isnull=True
            ).order_by("sort_order", "created_at", "id")
            section = next(
                (row for row in candidates if _compatible_config(row.config, required_kinds)), None
            )
            if section is None:
                if not (account_rows.exists() or project_rows.exists() or share_rows.exists()):
                    continue
                slug = base_slug
                suffix = 2
                while sections.filter(slug=slug).exists():
                    slug = f"{base_slug}-{suffix}"
                    suffix += 1
                last_order = sections.aggregate(last=Max("sort_order"))["last"]
                section_config = dict(config)
                if engine == "traded_portfolio":
                    kinds = config["allowed_instrument_kinds"]
                    section_config["allowed_instrument_kinds"] = [
                        *kinds,
                        *sorted(required_kinds.difference(kinds)),
                    ]
                section = sections.create(
                    workspace_id=workspace.pk,
                    slug=slug,
                    name=es if language == "es-ES" else en,
                    engine=engine,
                    template_key=template,
                    patrimony_bucket=bucket,
                    sort_order=0 if last_order is None else last_order + 1,
                    include_in_net_worth=source in default_sources,
                    include_in_portfolio=portfolio,
                    config=section_config,
                )
            account_rows.update(section_id=section.pk)
            project_rows.update(section_id=section.pk)
            share_rows.update(target_section_id=section.pk)
            by_source[source] = str(section.pk)

        preferences = SummaryPreference.objects.using(db).filter(
            workspace_id=workspace.pk, uses_section_ids=False
        )
        for preference in preferences.iterator():
            sources = _normalize_sources(preference.included_sources)
            if sources is None:
                sources = default_sources
            preferences.filter(pk=preference.pk).update(
                included_section_ids=[by_source[key] for key in sources if key in by_source],
                include_manual_assets="manual_assets" in sources,
                uses_section_ids=True,
            )


class Migration(migrations.Migration):
    dependencies = [
        ("workspaces", "0006_workspacesection_assetshare_target_section_and_more"),
        ("accounts", "0009_account_section_account_tracking_mode"),
        ("real_estate", "0009_realestateinvestment_section"),
        ("common", "0005_installationsettings_default_starter_kit_and_more"),
        ("transactions", "0004_transaction_quote_currency_length"),
    ]

    operations = [
        migrations.RunPython(add_section_foreign_keys, remove_section_foreign_keys),
        migrations.RunPython(backfill_sections, migrations.RunPython.noop),
    ]
