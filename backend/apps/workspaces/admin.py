from django.contrib import admin
from django.http import HttpRequest

from .models import Workspace, WorkspaceMembership, WorkspaceSection


class MembershipInline(admin.TabularInline):  # type: ignore[type-arg]
    model = WorkspaceMembership
    extra = 0


@admin.register(Workspace)
class WorkspaceAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("name", "slug", "base_currency", "archived_at")
    search_fields = ("name", "slug")
    inlines = (MembershipInline,)


@admin.register(WorkspaceMembership)
class WorkspaceMembershipAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("workspace", "user", "role", "created_at")
    list_filter = ("role",)
    autocomplete_fields = ("workspace", "user")


@admin.register(WorkspaceSection)
class WorkspaceSectionAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("name", "workspace", "engine", "sort_order", "archived_at")
    list_filter = ("engine", "patrimony_bucket", "archived_at")
    search_fields = ("name", "slug")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: WorkspaceSection | None = None
    ) -> bool:
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: WorkspaceSection | None = None
    ) -> bool:
        return False
