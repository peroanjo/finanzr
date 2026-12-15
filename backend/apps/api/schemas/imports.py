"""Import upload request serializers."""

from rest_framework import serializers

from apps.api.schemas.common import StrictSerializer


class UploadRequestSerializer(StrictSerializer):
    """Request body for account-bound imports; identity comes from the path."""

    file = serializers.FileField()


class AccountUploadRequestSerializer(StrictSerializer):
    """Request body for generic imports that select an account explicitly."""

    file = serializers.FileField()
    account_id = serializers.UUIDField(required=True)
