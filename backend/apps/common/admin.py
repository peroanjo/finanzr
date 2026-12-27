from typing import TYPE_CHECKING

from django.contrib import admin

from .models import InstallationSettings, PortfolioPreference

if TYPE_CHECKING:
    ModelAdminBase = admin.ModelAdmin[InstallationSettings]
else:
    ModelAdminBase = admin.ModelAdmin


@admin.register(InstallationSettings)
class InstallationSettingsAdmin(ModelAdminBase):
    fields = ("default_language", "default_starter_kit", "updated_at")
    readonly_fields = ("updated_at",)

    def has_add_permission(self, request: object) -> bool:
        return not InstallationSettings.objects.exists()

    def has_delete_permission(self, request: object, obj: object | None = None) -> bool:
        return False


@admin.register(PortfolioPreference)
class PortfolioPreferenceAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("user", "workspace", "include_manual_assets", "updated_at")
    autocomplete_fields = ("user", "workspace")
