from __future__ import annotations

from django.contrib import admin
from django.forms import ModelForm
from django.http import HttpRequest

from .models import RealEstateCashFlow, RealEstateInvestment


class CashFlowInline(admin.TabularInline):  # type: ignore[type-arg]
    model = RealEstateCashFlow
    extra = 0


@admin.register(RealEstateInvestment)
class RealEstateInvestmentAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("name", "workspace", "status", "start_date", "maturity_date")
    list_filter = ("status", "provider")
    search_fields = ("name", "provider_label")
    inlines = (CashFlowInline,)
    readonly_fields = ("section",)

    def save_model(
        self,
        request: HttpRequest,
        obj: RealEstateInvestment,
        form: ModelForm[RealEstateInvestment],
        change: bool,
    ) -> None:
        if change:
            obj.save(update_fields=(*form.changed_data, "updated_at"))
        else:
            super().save_model(request, obj, form, change)
