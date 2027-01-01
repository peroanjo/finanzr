import uuid
from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _


def default_summary_sources_value() -> list[str]:
    return ["savings", "manual_investments", "crowdfunding"]


class UUIDModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class TimeStampedModel(UUIDModel):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class InstallationSettings(models.Model):
    """Singleton settings shared by every user in a self-hosted installation."""

    SINGLETON_PK = 1

    class Language(models.TextChoices):
        SPANISH = "es-ES", _("Spanish")
        ENGLISH = "en", _("English")

    id = models.PositiveSmallIntegerField(primary_key=True, default=SINGLETON_PK, editable=False)
    default_language = models.CharField(
        _("default language"),
        max_length=5,
        choices=Language.choices,
        default=Language.SPANISH,
    )
    default_crowdfunding_tax_rate = models.DecimalField(
        _("default crowdfunding tax rate"),
        max_digits=5,
        decimal_places=2,
        default=Decimal("19.00"),
    )
    default_summary_sources = models.JSONField(
        _("default summary sources"),
        default=default_summary_sources_value,
    )
    default_starter_kit = models.CharField(max_length=64, default="classic")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("installation settings")
        verbose_name_plural = _("installation settings")

    def __str__(self) -> str:
        return str(_("Installation settings"))

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.pk = self.SINGLETON_PK
        super().save(*args, **kwargs)

    @classmethod
    def load(cls) -> "InstallationSettings":
        settings, _created = cls.objects.get_or_create(pk=cls.SINGLETON_PK)
        return settings


def parse_included_section_ids(value: object) -> tuple[uuid.UUID, ...]:
    message = _("Included sections must be a list of UUID strings")
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValidationError({"included_section_ids": message})
    try:
        return tuple(uuid.UUID(item) for item in value)
    except ValueError as exc:
        raise ValidationError({"included_section_ids": message}) from exc


class SectionPreference(models.Model):
    included_section_ids = models.JSONField(default=list, blank=True)
    include_manual_assets = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.clean()
        super().save(*args, **kwargs)

    def clean(self) -> None:
        super().clean()
        parse_included_section_ids(self.included_section_ids)


class SummaryPreference(SectionPreference):
    """Per-user, per-workspace composition of the net-worth overview."""

    user = models.ForeignKey(
        "users.User", on_delete=models.CASCADE, related_name="summary_preferences"
    )
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="summary_preferences"
    )
    included_sources = models.JSONField(default=list, verbose_name=_("included summary sources"))
    # False identifies legacy rows that still need backfilling. Inheritance has no row.
    uses_section_ids = models.BooleanField(default=False)

    class Meta:
        verbose_name = _("summary preference")
        verbose_name_plural = _("summary preferences")
        constraints = [
            models.UniqueConstraint(
                fields=("user", "workspace"), name="summary_preference_user_workspace_unique"
            )
        ]

    def __str__(self) -> str:
        return f"{self.user} · {self.workspace}"


class PortfolioPreference(SectionPreference):
    """Per-user, per-workspace composition of portfolio exposure."""

    user = models.ForeignKey(
        "users.User", on_delete=models.CASCADE, related_name="portfolio_preferences"
    )
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="portfolio_preferences"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("user", "workspace"), name="portfolio_preference_user_workspace_unique"
            )
        ]

    def __str__(self) -> str:
        return f"{self.user} · {self.workspace}"
