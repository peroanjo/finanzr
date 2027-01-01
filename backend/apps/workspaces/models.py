from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models import Q
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from apps.common.model_updates import placement_for_update
from apps.common.models import TimeStampedModel, UUIDModel

from .section_compatibility import validate_traded_account
from .section_templates import PatrimonyBucket, SectionEngine, validate_section_config

if TYPE_CHECKING:
    from apps.users.models import User


class Workspace(TimeStampedModel):
    is_personal = models.BooleanField(default=False, db_default=False)
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=80, unique=True)
    base_currency = models.CharField(max_length=3, default="EUR")
    timezone = models.CharField(max_length=64, default="Europe/Madrid")
    archived_at = models.DateTimeField(null=True, blank=True)
    members: models.ManyToManyField[User, WorkspaceMembership] = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        through="WorkspaceMembership",
        related_name="workspaces",
    )

    class Meta:
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name

    def has_currency_snapshots(self) -> bool:
        """Return whether changing the reporting currency would mix monetary bases."""
        return (
            self.asset_shares.exists()
            or AssetShare.objects.filter(
                Q(account__workspace=self)
                | Q(manual_asset__workspace=self)
                | Q(real_estate__workspace=self)
            ).exists()
            or self.accounts.filter(
                Q(snapshots__isnull=False) | Q(transactions__isnull=False)
            ).exists()
            or self.manual_assets.exists()
            or self.real_estate_investments.exists()
            or self.budget_lines.exists()
        )

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.base_currency = str(self.base_currency).strip().upper()
        if self.pk:
            previous = (
                type(self)
                .objects.filter(pk=self.pk)
                .values_list("base_currency", flat=True)
                .first()
            )
            if previous and previous != self.base_currency and self.has_currency_snapshots():
                raise ValidationError(
                    {
                        "base_currency": _(
                            "The reporting currency cannot be changed after financial data exists"
                        )
                    }
                )
        super().save(*args, **kwargs)


class WorkspaceMembership(UUIDModel):
    class Role(models.TextChoices):
        OWNER = "owner", _("Owner")
        EDITOR = "editor", _("Editor")
        VIEWER = "viewer", _("Viewer")

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships"
    )
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.VIEWER)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("workspace", "user"), name="workspace_membership_unique"
            )
        ]
        ordering = ("workspace", "user")

    def __str__(self) -> str:
        return f"{self.user} · {self.workspace} ({self.role})"


class WorkspaceInvitation(UUIDModel):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="invitations")
    email = models.EmailField()
    role = models.CharField(
        max_length=10,
        choices=WorkspaceMembership.Role.choices,
        default=WorkspaceMembership.Role.VIEWER,
    )
    token_hash = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="workspace_invitations_sent",
    )
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("workspace", "email"),
                condition=Q(accepted_at__isnull=True),
                name="pending_workspace_invitation_unique",
            )
        ]

    def __str__(self) -> str:
        return f"{self.email} · {self.workspace}"


class WorkspaceSection(TimeStampedModel):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="sections")
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=80)
    engine = models.CharField(max_length=24, choices=SectionEngine.choices)
    template_key = models.CharField(max_length=64, blank=True, default="")
    patrimony_bucket = models.CharField(
        max_length=16, choices=PatrimonyBucket.choices, default=PatrimonyBucket.INVESTED
    )
    icon = models.CharField(max_length=40, blank=True, default="")
    color = models.CharField(max_length=24, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    include_in_net_worth = models.BooleanField(default=True)
    include_in_portfolio = models.BooleanField(default=False)
    config = models.JSONField(default=dict, blank=True, encoder=DjangoJSONEncoder)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("sort_order", "created_at", "name")
        indexes = [models.Index(fields=("workspace", "archived_at", "sort_order"))]
        constraints = [
            models.UniqueConstraint(
                fields=("workspace", "slug"), name="workspace_section_slug_unique"
            ),
            models.UniqueConstraint(
                fields=("workspace", "id"), name="workspace_section_workspace_id_unique"
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        super().clean()
        self.slug = slugify(self.slug)
        if not self.slug:
            raise ValidationError({"slug": _("Section slug must contain letters or numbers")})
        previous = (
            type(self).objects.filter(pk=self.pk).values_list("engine", "workspace_id").first()
        )
        if previous is not None:
            previous_engine, previous_workspace_id = previous
            if previous_engine != self.engine:
                raise ValidationError({"engine": _("The section engine cannot be changed")})
            if previous_workspace_id != self.workspace_id:
                raise ValidationError({"workspace": _("The section workspace cannot be changed")})
        self.config = validate_section_config(self.engine, self.config)

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.clean()
        super().save(*args, **kwargs)


class AssetShare(UUIDModel):
    """Grant access to one canonical resource, never to its owner's other data."""

    class Access(models.TextChoices):
        READ = "read", _("Read only")
        EDIT = "edit", _("Can edit")

    target = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="asset_shares")
    target_section = models.ForeignKey(
        WorkspaceSection,
        null=True,
        blank=True,
        on_delete=models.RESTRICT,
        related_name="incoming_shares",
    )
    account = models.ForeignKey(
        "accounts.Account", null=True, blank=True, on_delete=models.CASCADE, related_name="shares"
    )
    manual_asset = models.ForeignKey(
        "portfolio.ManualAsset",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="shares",
    )
    real_estate = models.ForeignKey(
        "real_estate.RealEstateInvestment",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="shares",
    )
    access = models.CharField(max_length=8, choices=Access.choices, default=Access.READ)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(account__isnull=False, manual_asset__isnull=True, real_estate__isnull=True)
                    | Q(account__isnull=True, manual_asset__isnull=False, real_estate__isnull=True)
                    | Q(account__isnull=True, manual_asset__isnull=True, real_estate__isnull=False)
                ),
                name="share_exactly_one_resource",
            ),
            models.CheckConstraint(
                condition=Q(manual_asset__isnull=True) | Q(target_section__isnull=True),
                name="share_manual_has_no_section",
            ),
            models.UniqueConstraint(fields=("target", "account"), name="share_account_unique"),
            models.UniqueConstraint(fields=("target", "manual_asset"), name="share_manual_unique"),
            models.UniqueConstraint(fields=("target", "real_estate"), name="share_property_unique"),
        ]

    def clean(self) -> None:
        from apps.accounts.models import Account

        super().clean()
        if self.target_section_id is None:
            return
        try:
            section = WorkspaceSection.objects.using(self._state.db).get(pk=self.target_section_id)
        except WorkspaceSection.DoesNotExist as exc:
            raise ValidationError({"target_section": _("Section does not exist")}) from exc
        if section.workspace_id != self.target_id:
            raise ValidationError(
                {"target_section": _("Section must belong to the target workspace")}
            )
        if self.manual_asset_id is not None:
            raise ValidationError({"target_section": _("Manual assets cannot target a section")})
        account = None
        if self.account_id is not None:
            try:
                account = Account.objects.using(self._state.db).get(pk=self.account_id)
            except Account.DoesNotExist as exc:
                raise ValidationError({"account": _("Account does not exist")}) from exc
        if account is not None:
            engine = account.section_engine
        elif self.real_estate_id is not None:
            engine = SectionEngine.CASHFLOW_PROJECTS
        else:
            engine = None
        if section.engine != engine:
            raise ValidationError(
                {"target_section": _("Section engine must match the shared resource")}
            )
        if account is not None and section.engine == SectionEngine.TRADED_PORTFOLIO:
            try:
                validate_traded_account(account, section.config)
            except ValidationError as exc:
                raise ValidationError({"target_section": exc.messages}) from exc

    def save(self, *args: Any, **kwargs: Any) -> None:
        if (fields := kwargs.get("update_fields")) is not None:
            fields = kwargs["update_fields"] = set(fields)
        placement_for_update(
            self,
            kwargs.get("using"),
            fields,
            "target",
            "target_section",
            "account",
            "manual_asset",
            "real_estate",
        ).clean()
        super().save(*args, **kwargs)
