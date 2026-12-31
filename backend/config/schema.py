"""Explicit OpenAPI mapping for function-based API views."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal, cast

from apps.api.schemas.analytics import (
    AnalyticsBenchmarkCreateSerializer,
    AnalyticsBenchmarkResponseSerializer,
    AnalyticsBoardCreateSerializer,
    AnalyticsBoardExecuteResponseSerializer,
    AnalyticsBoardResponseSerializer,
    AnalyticsBoardUpdateSerializer,
    AnalyticsCatalogResponseSerializer,
    AnalyticsDefinitionSerializer,
    AnalyticsQueryResponseSerializer,
    AnalyticsWidgetCreateSerializer,
    AnalyticsWidgetReorderSerializer,
    AnalyticsWidgetResponseSerializer,
    AnalyticsWidgetUpdateSerializer,
)
from apps.api.schemas.auth import (
    AccountRequestSerializer,
    AdminUserRequestSerializer,
    AdminUserSerializer,
    AdminUserUpdateRequestSerializer,
    CsrfSerializer,
    DeleteAccountRequestSerializer,
    InstallationPreferencesRequestSerializer,
    InstallationPreferencesSerializer,
    InvitationAcceptRequestSerializer,
    InvitationRequestSerializer,
    InvitationSerializer,
    LoginRequestSerializer,
    PasswordRequestSerializer,
    PasswordResetConfirmRequestSerializer,
    PasswordResetRequestSerializer,
    PreferencesRequestSerializer,
    SetupRequestSerializer,
    SetupStatusSerializer,
    ShareCreateSerializer,
    ShareResponseSerializer,
    SharesResponseSerializer,
    ShareUpdateSerializer,
    UserSessionSerializer,
    WorkspaceRequestSerializer,
)
from apps.api.schemas.budget import (
    BudgetRequestSerializer,
    BudgetRowSerializer,
)
from apps.api.schemas.common import (
    API_BAD_REQUEST_SCHEMA,
    ApiErrorSerializer,
    ApiListSerializer,
    ApiObjectSerializer,
    ApiPayloadSerializer,
    OkSerializer,
)
from apps.api.schemas.export import WorkspaceExportResponseSerializer
from apps.api.schemas.imports import UploadRequestSerializer
from apps.api.schemas.market import (
    FxExposureResponseSerializer,
    FxRateRequestSerializer,
    FxRateResponseSerializer,
    FxRateUpdateRequestSerializer,
    PriceFetchResponseSerializer,
    PriceResponseSerializer,
    StockSplitRequestSerializer,
    StockSplitResponseSerializer,
)
from apps.api.schemas.overview import (
    NetWorthHistoryPointSerializer,
    OverviewResponseSerializer,
    SectionOverviewFieldsSerializer,
    SummaryResponseSerializer,
)
from apps.api.schemas.portfolio import (
    InvestmentPerformanceResponseSerializer,
    ManualAssetRequestSerializer,
    ManualAssetResponseSerializer,
    ManualAssetUpdateRequestSerializer,
    PortfolioAnalysisResponseSerializer,
    SectionPortfolioFieldsSerializer,
)
from apps.api.schemas.sections import (
    BalanceAccountCreateSerializer,
    BalanceAccountResponseSerializer,
    BalanceAccountUpdateSerializer,
    BalanceSnapshotCreateSerializer,
    BalanceSnapshotResponseSerializer,
    BalanceSnapshotUpdateSerializer,
    CashflowProjectCreateSerializer,
    CashflowProjectResponseSerializer,
    CashflowProjectUpdateSerializer,
    SectionAnalysisResponseSerializer,
    SectionCatalogSerializer,
    SectionChartResponseSerializer,
    SectionCreateSerializer,
    SectionImporterSerializer,
    SectionImportResponseSerializer,
    SectionInstrumentCreateSerializer,
    SectionInstrumentResponseSerializer,
    SectionInstrumentUpdateSerializer,
    SectionMoveSerializer,
    SectionPriceRequestSerializer,
    SectionReorderSerializer,
    SectionResponseSerializer,
    SectionStarterKitSerializer,
    SectionTransactionCreateSerializer,
    SectionTransactionResponseSerializer,
    SectionTransactionUpdateSerializer,
    SectionUpdateSerializer,
    TradedAccountCreateSerializer,
    TradedAccountResponseSerializer,
    TradedAccountUpdateSerializer,
)
from apps.market_data.models import Instrument
from drf_spectacular.extensions import OpenApiSerializerExtension
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, PolymorphicProxySerializer
from rest_framework.generics import GenericAPIView
from rest_framework.views import APIView

SECTION = "/api/sections/{section_id}"
SECTION_ACCOUNTS = f"{SECTION}/accounts"
SECTION_ACCOUNT = f"{SECTION_ACCOUNTS}/{{account_id}}"
SECTION_HISTORY = f"{SECTION}/history"
SECTION_SNAPSHOT = f"{SECTION_HISTORY}/{{account_id}}/{{value_date}}"
SECTION_PROJECTS = f"{SECTION}/projects"
SECTION_PROJECT = f"{SECTION_PROJECTS}/{{project_id}}"

SECTION_INSTRUMENTS = f"{SECTION}/instruments"
SECTION_INSTRUMENT = f"{SECTION_INSTRUMENTS}/{{instrument_id}}"
SECTION_TRANSACTIONS = f"{SECTION}/transactions"
SECTION_TRANSACTION = f"{SECTION_TRANSACTIONS}/{{transaction_id}}"
SECTION_PRICES = f"{SECTION}/prices"
SECTION_PRICE_FETCH = f"{SECTION_PRICES}/fetch"
SECTION_SPLITS = f"{SECTION}/splits"
SECTION_ANALYSIS = f"{SECTION}/analysis"
SECTION_PERFORMANCE = f"{SECTION}/performance"
SECTION_CHART = f"{SECTION}/chart/{{instrument_id}}"
SECTION_IMPORT = f"{SECTION}/imports/{{account_id}}"
SECTION_IMPORTERS = f"{SECTION}/importers"


LIST_PATHS = frozenset(
    {
        "/api/audit-events",
        "/api/importers",
        "/api/net-worth-history",
        "/api/portfolio",
    }
)

CREATED_POST_PATHS = frozenset(
    {
        "/api/administration/users",
        "/api/analytics/benchmarks",
        "/api/analytics/boards",
        "/api/analytics/boards/{board_id}/widgets",
        "/api/auth/setup",
        "/api/fx-rates",
        "/api/portfolio",
        "/api/workspaces/invitations",
        "/api/workspaces/shares",
        "/api/sections",
        "/api/sections/apply-starter-kit",
        SECTION_ACCOUNTS,
        SECTION_HISTORY,
        SECTION_INSTRUMENTS,
        SECTION_TRANSACTIONS,
        SECTION_PROJECTS,
    }
)

USER_SESSION_PATHS = frozenset(
    {
        "/api/auth/account",
        "/api/auth/login",
        "/api/auth/me",
        "/api/auth/preferences",
        "/api/workspaces/current",
        "/api/workspaces/invitations/accept",
    }
)


class SectionReportSchemaExtension(OpenApiSerializerExtension):  # type: ignore[no-untyped-call]
    """Document section-only fields alongside each report's summary fields."""

    section_fields: type[SectionOverviewFieldsSerializer] | type[SectionPortfolioFieldsSerializer]

    def map_serializer(
        self, auto_schema: AutoSchema, direction: Literal["request", "response"]
    ) -> dict[str, Any]:
        map_serializer = cast(Callable[..., dict[str, Any]], auto_schema._map_serializer)
        schema = map_serializer(self.target, direction, bypass_extensions=True)
        section_fields = auto_schema.resolve_serializer(self.section_fields(), direction)
        return {**schema, "allOf": [section_fields.ref]}


class SectionOverviewSchemaExtension(SectionReportSchemaExtension):  # type: ignore[no-untyped-call]
    target_class = SummaryResponseSerializer
    section_fields = SectionOverviewFieldsSerializer


class SectionPortfolioSchemaExtension(SectionReportSchemaExtension):  # type: ignore[no-untyped-call]
    target_class = PortfolioAnalysisResponseSerializer
    section_fields = SectionPortfolioFieldsSerializer


class SectionAccountRequestSchemaExtension(OpenApiSerializerExtension):  # type: ignore[no-untyped-call]
    target_class = BalanceAccountUpdateSerializer
    match_subclasses = True

    def map_serializer(
        self, auto_schema: AutoSchema, direction: Literal["request", "response"]
    ) -> dict[str, Any]:
        map_serializer = cast(Callable[..., dict[str, Any]], auto_schema._map_serializer)
        schema = map_serializer(self.target, direction, bypass_extensions=True)
        return {**schema, "additionalProperties": False}


class PublicAutoSchema(AutoSchema):
    """Describe every function-based endpoint with explicit typed serializers."""

    def get_override_parameters(self) -> list[Any]:
        parameters = list(super().get_override_parameters())
        path = self.path.rstrip("/")
        if path == "/api/sections" and self.method == "GET":
            parameters.append(
                OpenApiParameter(
                    name="include_archived",
                    type=OpenApiTypes.INT,
                    location=OpenApiParameter.QUERY,
                    enum=[1],
                )
            )
        elif self.method == "GET" and path in {
            SECTION_TRANSACTIONS,
            SECTION_ANALYSIS,
            SECTION_PERFORMANCE,
            SECTION_CHART,
        }:
            if path != SECTION_CHART:
                parameters.append(
                    OpenApiParameter(
                        "account_id",
                        OpenApiTypes.STR,
                        description="Visible account UUID or the literal 'all'.",
                    )
                )
            if path == SECTION_TRANSACTIONS:
                parameters.append(
                    OpenApiParameter(
                        "instrument_kind", OpenApiTypes.STR, enum=Instrument.Kind.values
                    )
                )
            if path in {SECTION_ANALYSIS, SECTION_PERFORMANCE}:
                parameters.append(
                    OpenApiParameter("ignore_savebacks", OpenApiTypes.INT, enum=[0, 1])
                )
            if path in {SECTION_PERFORMANCE, SECTION_CHART}:
                parameters.extend(
                    [
                        OpenApiParameter(
                            "range",
                            OpenApiTypes.STR,
                            enum=["6m", "1y", "2y", "all"] if path == SECTION_PERFORMANCE else None,
                        ),
                        OpenApiParameter("start", OpenApiTypes.DATE),
                        OpenApiParameter("end", OpenApiTypes.DATE),
                    ]
                )
            if path == SECTION_CHART:
                parameters.append(
                    OpenApiParameter(
                        "interval", OpenApiTypes.STR, enum=["15m", "1h", "4h", "1d", "1wk", "1mo"]
                    )
                )
        elif path == SECTION_HISTORY and self.method == "GET":
            parameters.append(
                OpenApiParameter(
                    name="account_id",
                    type=OpenApiTypes.UUID,
                    location=OpenApiParameter.QUERY,
                    required=False,
                )
            )
        elif path == SECTION_SNAPSHOT:
            parameters.append(
                OpenApiParameter(
                    name="value_date",
                    type=OpenApiTypes.DATE,
                    location=OpenApiParameter.PATH,
                    required=True,
                )
            )
        return parameters

    def _base_serializer(self) -> Any:
        view = self.view
        if isinstance(view, GenericAPIView):
            base_get_serializer: Any = super()._get_serializer
            return base_get_serializer()
        if isinstance(view, APIView):
            return ApiObjectSerializer()
        return ApiObjectSerializer()

    def _get_request_body(self, direction: str = "request") -> Any:
        if self.method == "DELETE" and self.path.rstrip("/") == "/api/account":
            original_method = self.method
            self.method = "POST"
            try:
                return cast(Any, super()._get_request_body)(direction)
            finally:
                self.method = original_method
        body = cast(Any, super()._get_request_body)(direction)
        path = self.path.rstrip("/")
        if body is not None and path in {SECTION_ACCOUNTS, SECTION_ACCOUNT}:
            balance = (
                BalanceAccountCreateSerializer()
                if path == SECTION_ACCOUNTS
                else BalanceAccountUpdateSerializer(partial=True)
            )
            balance_ref = self.resolve_serializer(balance, "request").ref
            for content in body["content"].values():
                # The traded request also accepts the common fields by themselves.
                content["schema"] = {
                    "description": "Use the request schema for the section's engine.",
                    "anyOf": [balance_ref, content["schema"]],
                }
        return body

    def get_request_serializer(self) -> Any:
        if self.method == "DELETE" and self.path.rstrip("/") == "/api/account":
            return DeleteAccountRequestSerializer()
        if self.method not in {"POST", "PUT", "PATCH"}:
            return None
        path = self.path.rstrip("/")
        family_path = path.split("/{", 1)[0]
        if path == "/api/auth/login":
            return LoginRequestSerializer()
        if path == "/api/auth/setup":
            return SetupRequestSerializer()
        if path == "/api/account":
            return DeleteAccountRequestSerializer()
        if path == "/api/auth/preferences":
            return PreferencesRequestSerializer()
        if path == "/api/installation/preferences":
            return InstallationPreferencesRequestSerializer()
        if path == "/api/auth/account":
            return AccountRequestSerializer()
        if path == "/api/auth/password":
            return PasswordRequestSerializer()
        if path == "/api/auth/password-reset":
            return PasswordResetRequestSerializer()
        if path == "/api/auth/password-reset/confirm":
            return PasswordResetConfirmRequestSerializer()
        if path == "/api/workspaces/current":
            return WorkspaceRequestSerializer()
        if path == "/api/workspaces/invitations":
            return InvitationRequestSerializer()
        if path == "/api/workspaces/invitations/accept":
            return InvitationAcceptRequestSerializer()
        section_requests = {
            SECTION_ACCOUNTS: TradedAccountCreateSerializer,
            SECTION_ACCOUNT: TradedAccountUpdateSerializer,
            SECTION_INSTRUMENTS: SectionInstrumentCreateSerializer,
            SECTION_INSTRUMENT: SectionInstrumentUpdateSerializer,
            SECTION_TRANSACTIONS: SectionTransactionCreateSerializer,
            SECTION_TRANSACTION: SectionTransactionUpdateSerializer,
            SECTION_PRICES: SectionPriceRequestSerializer,
            SECTION_SPLITS: StockSplitRequestSerializer,
            SECTION_IMPORT: UploadRequestSerializer,
            SECTION_PROJECTS: CashflowProjectCreateSerializer,
            SECTION_PROJECT: CashflowProjectUpdateSerializer,
        }
        if path in section_requests:
            return section_requests[path]()
        if path == SECTION_PRICE_FETCH:
            return None
        if path == SECTION_HISTORY:
            return BalanceSnapshotCreateSerializer()
        if path == SECTION_SNAPSHOT:
            return BalanceSnapshotUpdateSerializer()
        if path == "/api/sections":
            return SectionCreateSerializer()
        if path == "/api/sections/{section_id}":
            return SectionUpdateSerializer()
        if path == "/api/sections/reorder":
            return SectionReorderSerializer()
        if path == "/api/sections/apply-starter-kit":
            return SectionStarterKitSerializer()
        if path == "/api/sections/{section_id}/move-resource":
            return SectionMoveSerializer()
        if path == "/api/analytics/query":
            return AnalyticsDefinitionSerializer()
        if path == "/api/analytics/benchmarks":
            return AnalyticsBenchmarkCreateSerializer()
        if path == "/api/analytics/boards":
            return AnalyticsBoardCreateSerializer()
        if path == "/api/analytics/boards/{board_id}":
            return AnalyticsBoardUpdateSerializer()
        if path == "/api/analytics/boards/{board_id}/widgets":
            return AnalyticsWidgetCreateSerializer()
        if path == "/api/analytics/boards/{board_id}/widgets/reorder":
            return AnalyticsWidgetReorderSerializer()
        if path == "/api/analytics/boards/{board_id}/widgets/{widget_id}":
            return AnalyticsWidgetUpdateSerializer()
        if path == "/api/workspaces/shares":
            return ShareCreateSerializer()
        if path == "/api/workspaces/shares/{share_id}":
            return ShareUpdateSerializer()
        if path == "/api/administration/users":
            return AdminUserRequestSerializer()
        if path == "/api/administration/users/{user_id}":
            return AdminUserUpdateRequestSerializer()
        if family_path == "/api/portfolio":
            return (
                ManualAssetUpdateRequestSerializer()
                if "{" in path
                else ManualAssetRequestSerializer()
            )
        if path == "/api/budget":
            return BudgetRequestSerializer(many=True)
        if family_path == "/api/fx-rates":
            return FxRateUpdateRequestSerializer() if "{" in path else FxRateRequestSerializer()
        return ApiPayloadSerializer()

    def get_response_serializers(self) -> Any:
        path = self.path.rstrip("/")
        family_path = path.split("/{", 1)[0]
        response = self._base_serializer()
        if path in USER_SESSION_PATHS:
            response = UserSessionSerializer
        elif path == "/api/auth/setup":
            response = SetupStatusSerializer if self.method == "GET" else UserSessionSerializer
        elif path == "/api/auth/csrf":
            response = CsrfSerializer
        elif path in {
            "/api/auth/logout",
            "/api/auth/password",
            "/api/auth/password-reset",
            "/api/auth/password-reset/confirm",
        }:
            response = OkSerializer
        elif path == "/api/installation/preferences":
            response = InstallationPreferencesSerializer
        elif path == "/api/workspaces/invitations":
            response = InvitationSerializer
        elif path == "/api/section-templates":
            response = SectionCatalogSerializer
        elif path == "/api/analytics/catalog":
            response = AnalyticsCatalogResponseSerializer
        elif path == "/api/analytics/benchmarks":
            response = (
                ApiObjectSerializer
                if self.method == "GET"
                else AnalyticsBenchmarkResponseSerializer
            )
        elif path == "/api/analytics/query":
            response = AnalyticsQueryResponseSerializer
        elif path == "/api/analytics/boards":
            response = AnalyticsBoardResponseSerializer(many=self.method == "GET")
        elif path in {
            "/api/analytics/boards/{board_id}",
            "/api/analytics/boards/{board_id}/widgets/reorder",
        }:
            response = AnalyticsBoardResponseSerializer
        elif path == "/api/analytics/boards/{board_id}/execute":
            response = AnalyticsBoardExecuteResponseSerializer
        elif path in {
            "/api/analytics/boards/{board_id}/widgets",
            "/api/analytics/boards/{board_id}/widgets/{widget_id}",
        }:
            response = AnalyticsWidgetResponseSerializer
        elif path == "/api/analytics/boards/{board_id}/widgets/{widget_id}/execute":
            response = AnalyticsQueryResponseSerializer
        elif path in {SECTION_ACCOUNTS, SECTION_ACCOUNT}:
            response = PolymorphicProxySerializer(
                component_name="SectionAccount",
                serializers={
                    "balance": BalanceAccountResponseSerializer,
                    "traded": TradedAccountResponseSerializer,
                },
                resource_type_field_name="tracking_mode",
                many=self.method == "GET",
            )
        elif path in {SECTION_HISTORY, SECTION_SNAPSHOT}:
            response = BalanceSnapshotResponseSerializer(many=self.method == "GET")
        elif path in {SECTION_PROJECTS, SECTION_PROJECT}:
            response = CashflowProjectResponseSerializer(
                many=path == SECTION_PROJECTS and self.method == "GET"
            )
        elif path in {SECTION_INSTRUMENTS, SECTION_INSTRUMENT}:
            response = SectionInstrumentResponseSerializer(many=self.method == "GET")
        elif path in {SECTION_TRANSACTIONS, SECTION_TRANSACTION}:
            response = SectionTransactionResponseSerializer(many=self.method == "GET")
        elif path == SECTION_PRICES:
            response = PriceResponseSerializer(many=True) if self.method == "GET" else OkSerializer
        elif path == SECTION_PRICE_FETCH:
            response = PriceFetchResponseSerializer
        elif path == SECTION_SPLITS:
            response = StockSplitResponseSerializer(many=self.method == "GET")
        elif path == SECTION_ANALYSIS:
            response = SectionAnalysisResponseSerializer
        elif path == SECTION_PERFORMANCE:
            response = InvestmentPerformanceResponseSerializer
        elif path == SECTION_CHART:
            response = SectionChartResponseSerializer
        elif path == SECTION_IMPORT:
            response = SectionImportResponseSerializer
        elif path == SECTION_IMPORTERS:
            response = SectionImporterSerializer(many=True)
        elif family_path == "/api/sections" or path.startswith("/api/sections/"):
            response = SectionResponseSerializer(
                many=path in {"/api/sections/reorder", "/api/sections/apply-starter-kit"}
                or (path == "/api/sections" and self.method == "GET"),
            )
        elif path == "/api/workspaces/shares" and self.method == "GET":
            response = SharesResponseSerializer
        elif family_path == "/api/workspaces/shares":
            response = ShareResponseSerializer
        elif path == "/api/administration/users":
            response = AdminUserSerializer(many=self.method == "GET")
        elif path == "/api/administration/users/{user_id}":
            response = AdminUserSerializer
        elif path == "/api/account/export":
            response = WorkspaceExportResponseSerializer
        elif path == "/api/overview":
            response = OverviewResponseSerializer
        elif path == "/api/summary":
            response = SummaryResponseSerializer
        elif path == "/api/net-worth-history":
            response = NetWorthHistoryPointSerializer(many=True)
        elif path == "/api/portfolio-analysis":
            response = PortfolioAnalysisResponseSerializer
        elif family_path == "/api/portfolio":
            response = ManualAssetResponseSerializer(many=self.method == "GET")
        elif path == "/api/fx-rates/exposure":
            response = FxExposureResponseSerializer
        elif family_path == "/api/fx-rates":
            response = FxRateResponseSerializer(many=self.method == "GET")
        elif path == "/api/budget":
            response = BudgetRowSerializer(many=True)
        elif self.method == "GET" and path in LIST_PATHS:
            response = ApiListSerializer(many=True)
        responses: dict[int, Any] = {
            200: response,
            400: API_BAD_REQUEST_SCHEMA,
            403: ApiErrorSerializer,
        }
        if self.method == "POST" and path in CREATED_POST_PATHS:
            responses[201] = response
            if path != "/api/fx-rates":
                responses.pop(200, None)
        if self.method == "DELETE" and family_path not in {
            "/api/account",
            "/api/administration/users",
        }:
            responses[200] = OkSerializer
        if self.method == "DELETE" and path in {
            "/api/account",
            "/api/administration/users/{user_id}",
        }:
            responses = {204: None, 400: API_BAD_REQUEST_SCHEMA, 403: ApiErrorSerializer}
            if path == "/api/account":
                responses[409] = ApiErrorSerializer
        if (family_path == "/api/sections" and "{section_id}" in path) or (
            family_path == "/api/workspaces/shares" and self.method != "GET"
        ):
            responses[404] = ApiErrorSerializer
        if (
            family_path in {"/api/sections", "/api/workspaces/shares"}
            or path.startswith("/api/sections/")
            or path in {"/api/section-templates", "/api/auth/preferences"}
            or (path == "/api/auth/setup" and self.method == "POST")
        ):
            responses[409] = ApiErrorSerializer
        if self.method == "GET" and path in {SECTION_PRICES, SECTION_ANALYSIS, SECTION_CHART}:
            responses[502] = ApiErrorSerializer
        if path == SECTION_HISTORY and self.method == "POST":
            responses[409] = OpenApiResponse(
                response=ApiErrorSerializer,
                description=(
                    "A close already exists for the selected account and month. "
                    "Edit the existing close. Also returned for archived sections."
                ),
            )
        if self.method == "DELETE" and path in {
            "/api/sections/{section_id}",
            "/api/workspaces/shares/{share_id}",
            "/api/analytics/boards/{board_id}",
            "/api/analytics/boards/{board_id}/widgets/{widget_id}",
            "/api/analytics/benchmarks/{benchmark_id}",
        }:
            responses.pop(200, None)
            responses[204] = None
        return responses
