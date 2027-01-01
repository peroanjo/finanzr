"""Authentication, workspace membership, and user settings serializers."""

from typing import Any

from rest_framework import serializers

from apps.api.schemas.sections import (
    INSTRUMENT_KINDS,
    PREFERENCE_SCOPES,
    STARTER_KIT_KEYS,
    SectionResponseSerializer,
)

ACCOUNT_TRACKING_MODES = ("balance", "traded")


class LoginRequestSerializer(serializers.Serializer[dict[str, Any]]):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class SetupStatusSerializer(serializers.Serializer[dict[str, Any]]):
    needs_setup = serializers.BooleanField()


class SetupRequestSerializer(serializers.Serializer[dict[str, Any]]):
    display_name = serializers.CharField(max_length=120)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)
    password_confirmation = serializers.CharField(write_only=True)
    base_currency = serializers.CharField(required=False, default="EUR", max_length=3)
    language = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class WorkspaceRequestSerializer(serializers.Serializer[dict[str, Any]]):
    workspace_id = serializers.UUIDField()


class PasswordRequestSerializer(serializers.Serializer[dict[str, Any]]):
    current_password = serializers.CharField(write_only=True)
    password = serializers.CharField(write_only=True)
    password_confirmation = serializers.CharField(write_only=True)


class DeleteAccountRequestSerializer(serializers.Serializer[dict[str, Any]]):
    password = serializers.CharField(write_only=True)


class PreferencesRequestSerializer(serializers.Serializer[dict[str, Any]]):
    language = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    summary_sources = serializers.ListField(
        child=serializers.CharField(), required=False, allow_null=True
    )

    overview_section_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, allow_null=True
    )
    overview_include_manual_assets = serializers.BooleanField(required=False)
    portfolio_section_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, allow_null=True
    )
    portfolio_include_manual_assets = serializers.BooleanField(required=False)


class InstallationPreferencesRequestSerializer(serializers.Serializer[dict[str, Any]]):
    default_language = serializers.CharField(required=False)
    default_crowdfunding_tax_rate = serializers.DecimalField(
        max_digits=8, decimal_places=4, required=False
    )
    default_summary_sources = serializers.ListField(child=serializers.CharField(), required=False)
    default_starter_kit = serializers.ChoiceField(choices=STARTER_KIT_KEYS, required=False)


class InstallationPreferencesSerializer(InstallationPreferencesRequestSerializer):
    language = serializers.CharField(required=False)


class AccountRequestSerializer(serializers.Serializer[dict[str, Any]]):
    email = serializers.EmailField()
    display_name = serializers.CharField(required=False, allow_blank=True, max_length=120)
    current_password = serializers.CharField(write_only=True)


class InvitationRequestSerializer(serializers.Serializer[dict[str, Any]]):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=("editor", "viewer"), required=False)


class InvitationAcceptRequestSerializer(serializers.Serializer[dict[str, Any]]):
    token = serializers.CharField(write_only=True)


class PasswordResetRequestSerializer(serializers.Serializer[dict[str, Any]]):
    email = serializers.EmailField()


class PasswordResetConfirmRequestSerializer(serializers.Serializer[dict[str, Any]]):
    uid = serializers.CharField(write_only=True)
    token = serializers.CharField(write_only=True)
    password = serializers.CharField(write_only=True)


class AdminUserRequestSerializer(serializers.Serializer[dict[str, Any]]):
    email = serializers.EmailField()
    display_name = serializers.CharField(required=False, allow_blank=True)
    role = serializers.ChoiceField(choices=("admin", "user"), required=False)
    password = serializers.CharField(write_only=True)
    password_confirmation = serializers.CharField(write_only=True)


class AdminUserUpdateRequestSerializer(serializers.Serializer[dict[str, Any]]):
    email = serializers.EmailField(required=False)
    display_name = serializers.CharField(required=False, allow_blank=True)
    role = serializers.ChoiceField(choices=("admin", "user", "demo"), required=False)
    is_active = serializers.BooleanField(required=False)
    password = serializers.CharField(write_only=True, required=False)
    password_confirmation = serializers.CharField(write_only=True, required=False)


class WorkspaceSummarySerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    name = serializers.CharField()
    slug = serializers.SlugField()
    base_currency = serializers.CharField()
    role = serializers.CharField()


class UserSessionSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    email = serializers.EmailField()
    display_name = serializers.CharField(allow_blank=True)
    role = serializers.CharField()
    language = serializers.CharField()
    preferred_language = serializers.CharField(allow_null=True)
    default_language = serializers.CharField()
    default_crowdfunding_tax_rate = serializers.FloatField()
    summary_sources = serializers.ListField(child=serializers.CharField())
    summary_sources_scope = serializers.CharField()
    default_summary_sources = serializers.ListField(child=serializers.CharField())
    summary_source_keys = serializers.ListField(child=serializers.CharField())
    default_starter_kit = serializers.ChoiceField(choices=STARTER_KIT_KEYS)
    sections = SectionResponseSerializer(many=True)
    needs_onboarding = serializers.BooleanField()
    overview_section_ids = serializers.ListField(child=serializers.UUIDField())
    overview_include_manual_assets = serializers.BooleanField()
    overview_preference_scope = serializers.ChoiceField(choices=PREFERENCE_SCOPES)
    portfolio_section_ids = serializers.ListField(child=serializers.UUIDField())
    portfolio_include_manual_assets = serializers.BooleanField()
    portfolio_preference_scope = serializers.ChoiceField(choices=PREFERENCE_SCOPES)
    active_workspace_id = serializers.UUIDField(allow_null=True)
    workspaces = WorkspaceSummarySerializer(many=True)
    csrfToken = serializers.CharField(required=False)


class CsrfSerializer(serializers.Serializer[dict[str, Any]]):
    csrfToken = serializers.CharField()


class InvitationSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    token = serializers.CharField()
    expires_at = serializers.DateTimeField()


class AdminUserSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    email = serializers.EmailField()
    display_name = serializers.CharField(allow_blank=True)
    role = serializers.CharField()
    is_active = serializers.BooleanField()
    is_self = serializers.BooleanField()
    date_joined = serializers.DateTimeField()
    last_login = serializers.DateTimeField(allow_null=True)


class ShareUpdateSerializer(serializers.Serializer[dict[str, Any]]):
    access = serializers.ChoiceField(choices=("read", "edit"), required=False)
    target_section_id = serializers.UUIDField(allow_null=True, required=False)


class ShareCreateSerializer(ShareUpdateSerializer):
    kind = serializers.ChoiceField(choices=("account", "manual_asset", "real_estate"))
    resource_id = serializers.UUIDField()
    target_id = serializers.UUIDField()
    access = serializers.ChoiceField(choices=("read", "edit"))


class ShareResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    kind = serializers.CharField()
    resource_id = serializers.UUIDField()
    name = serializers.CharField()
    target_id = serializers.UUIDField()
    target_name = serializers.CharField()
    access = serializers.ChoiceField(choices=("read", "edit"))
    target_section_id = serializers.UUIDField(allow_null=True)
    target_section_name = serializers.CharField(allow_null=True)
    tracking_mode = serializers.ChoiceField(
        choices=ACCOUNT_TRACKING_MODES, required=False, allow_null=True
    )
    required_instrument_kinds = serializers.ListField(
        child=serializers.ChoiceField(choices=INSTRUMENT_KINDS),
        required=False,
    )
    has_unavailable_importer = serializers.BooleanField(required=False)


class ShareTargetSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    name = serializers.CharField()
    sections = SectionResponseSerializer(many=True)


class ShareResourceSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    kind = serializers.CharField()
    name = serializers.CharField()
    workspace_id = serializers.UUIDField()
    workspace_name = serializers.CharField(required=False)
    tracking_mode = serializers.ChoiceField(
        choices=ACCOUNT_TRACKING_MODES, required=False, allow_null=True
    )
    required_instrument_kinds = serializers.ListField(
        child=serializers.ChoiceField(choices=INSTRUMENT_KINDS),
        required=False,
    )
    has_unavailable_importer = serializers.BooleanField(required=False)


class SharesResponseSerializer(serializers.Serializer[dict[str, Any]]):
    resources = ShareResourceSerializer(many=True)
    native = ShareResourceSerializer(many=True)
    targets = ShareTargetSerializer(many=True)
    outgoing = ShareResponseSerializer(many=True)
    incoming = ShareResponseSerializer(many=True)
