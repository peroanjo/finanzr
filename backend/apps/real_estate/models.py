from typing import Any

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.common.model_updates import placement_for_update
from apps.common.models import TimeStampedModel, UUIDModel
from apps.workspaces.models import WorkspaceSection
from apps.workspaces.section_templates import SectionEngine


class RealEstateInvestment(TimeStampedModel):
    class Status(models.TextChoices):
        ACTIVE = "active", _("Active")
        COMPLETED = "completed", _("Completed")
        DEFAULTED = "defaulted", _("Defaulted")
        CANCELLED = "cancelled", _("Cancelled")

    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="real_estate_investments"
    )
    section = models.ForeignKey(
        "workspaces.WorkspaceSection",
        null=True,
        blank=True,
        on_delete=models.RESTRICT,
        related_name="real_estate_investments",
    )
    provider = models.ForeignKey(
        "accounts.FinancialProvider",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="real_estate_investments",
    )
    provider_label = models.CharField(max_length=160, blank=True)
    name = models.CharField(max_length=200)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    start_date = models.DateField()
    maturity_date = models.DateField(null=True, blank=True)
    expected_profit = models.DecimalField(max_digits=24, decimal_places=8, null=True, blank=True)
    expected_irr = models.DecimalField(max_digits=12, decimal_places=8, null=True, blank=True)
    expected_term_months = models.PositiveSmallIntegerField(null=True, blank=True)
    origin = models.CharField(max_length=160, blank=True)
    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text=_("Optional withholding tax rate override percentage."),
    )
    # Cash flows are entered directly in the workspace reporting currency.
    currency = models.CharField(max_length=3)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-start_date", "name")

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        super().clean()
        if self.section_id is None:
            return
        try:
            section = WorkspaceSection.objects.using(self._state.db).get(pk=self.section_id)
        except WorkspaceSection.DoesNotExist as exc:
            raise ValidationError({"section": _("Section does not exist")}) from exc
        if section.workspace_id != self.workspace_id:
            raise ValidationError({"section": _("Section must belong to the project workspace")})
        if section.engine != SectionEngine.CASHFLOW_PROJECTS:
            raise ValidationError({"section": _("Projects require a cash-flow section")})

    def save(self, *args: Any, **kwargs: Any) -> None:
        if (fields := kwargs.get("update_fields")) is not None:
            fields = kwargs["update_fields"] = set(fields)
        placement = placement_for_update(self, kwargs.get("using"), fields, "workspace", "section")
        placement.clean()
        if not self.currency and (fields is None or "currency" in fields):
            self.currency = placement.workspace.base_currency
        super().save(*args, **kwargs)


class RealEstateCashFlow(UUIDModel):
    class FlowType(models.TextChoices):
        CONTRIBUTION = "contribution", _("Contribution")
        REINVESTMENT = "reinvestment", _("Reinvestment")
        CAPITAL_RETURN = "capital_return", _("Capital return")
        PROFIT = "profit", _("Profit")

    investment = models.ForeignKey(
        RealEstateInvestment, on_delete=models.PROTECT, related_name="cash_flows"
    )
    effective_date = models.DateField(null=True, blank=True)
    flow_type = models.CharField(max_length=16, choices=FlowType.choices)
    amount = models.DecimalField(max_digits=24, decimal_places=8)
    withholding_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text=_("Withholding rate applied to this profit flow."),
    )
    is_external = models.BooleanField(default=False)
    source_note = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("effective_date", "created_at")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gte=0), name="real_estate_cash_flow_nonnegative"
            )
        ]

    def __str__(self) -> str:
        return f"{self.investment} · {self.get_flow_type_display()}"
