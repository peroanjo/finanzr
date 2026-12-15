"""Financial overview and net worth history serializers."""

from typing import Any

from rest_framework import serializers


class SummarySourceBreakdownSerializer(serializers.Serializer[dict[str, Any]]):
    key = serializers.CharField()
    value = serializers.FloatField()
    included = serializers.BooleanField()


class SummaryResponseSerializer(serializers.Serializer[dict[str, Any]]):
    total_savings = serializers.FloatField()
    total_investments = serializers.FloatField()
    total_real_estate = serializers.FloatField()
    net_worth = serializers.FloatField()
    net_worth_change = serializers.FloatField()
    total_interest = serializers.FloatField()
    summary_sources = serializers.ListField(child=serializers.CharField())
    summary_sources_scope = serializers.ChoiceField(choices=("personal", "installation"))
    source_breakdown = SummarySourceBreakdownSerializer(many=True)


class NetWorthHistoryPointSerializer(serializers.Serializer[dict[str, Any]]):
    fecha = serializers.CharField()
    ahorro = serializers.FloatField()
    ahorro_intereses = serializers.FloatField()
    balances = serializers.FloatField()
    balance_aportes = serializers.FloatField()
    inversiones = serializers.FloatField()
    total = serializers.FloatField()
    inv_aportes = serializers.FloatField()
    source_totals = serializers.DictField(child=serializers.FloatField())
    source_contributions = serializers.DictField(child=serializers.FloatField())


class OverviewResponseSerializer(serializers.Serializer[dict[str, Any]]):
    summary = SummaryResponseSerializer()
    history = NetWorthHistoryPointSerializer(many=True)
