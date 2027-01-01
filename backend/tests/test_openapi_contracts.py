from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import yaml
from django.core.management import call_command
from django.test import SimpleTestCase


class OpenApiMutationContractTests(SimpleTestCase):
    def test_financial_mutations_have_real_request_shapes(self) -> None:
        output = Path(self._temp_schema())
        try:
            document = yaml.safe_load(output.read_text())
        finally:
            output.unlink(missing_ok=True)

        retired_prefixes = {
            "account-imports",
            "savings",
            "investments",
            "real-estate",
            "fund-accounts",
            "stock-accounts",
            "crypto-accounts",
            "funds",
            "stocks",
            "cryptos",
            "orders",
            "fund-orders",
            "fund-prices",
            "stock-orders",
            "crypto-orders",
            "stock-prices",
            "crypto-prices",
            "fund-analysis",
            "stock-analysis",
            "crypto-analysis",
            "stock-splits",
            "fund-chart",
            "stock-chart",
            "crypto-chart",
            "investment-performance",
        }
        published_prefixes = {path.split("/")[2] for path in document["paths"]}
        assert published_prefixes.isdisjoint(retired_prefixes)
        assert {
            "workspaces",
            "auth",
            "administration",
            "installation",
            "account",
            "audit-events",
            "importers",
            "sections",
            "section-templates",
            "overview",
            "summary",
            "net-worth-history",
            "portfolio",
            "portfolio-analysis",
            "budget",
            "fx-rates",
        } <= published_prefixes

        portfolio = self._request_schema(document, "/api/portfolio", "post")
        assert set(portfolio["required"]) == {"name", "asset_class", "value"}
        assert set(portfolio["properties"]) == {
            "name",
            "asset_class",
            "subtype",
            "platform",
            "value",
        }
        assert portfolio["properties"]["name"]["maxLength"] == 200
        assert portfolio["properties"]["asset_class"]["maxLength"] == 80
        assert portfolio["properties"]["subtype"]["maxLength"] == 120
        assert portfolio["properties"]["platform"]["maxLength"] == 160
        assert "required" not in self._request_schema(document, "/api/portfolio/{asset_id}", "put")
        portfolio_parameter = document["paths"]["/api/portfolio/{asset_id}"]["put"]["parameters"][0]
        assert portfolio_parameter["name"] == "asset_id"
        assert portfolio_parameter["schema"] == {"type": "string", "format": "uuid"}
        portfolio_response = document["paths"]["/api/portfolio"]["get"]["responses"]["200"]
        portfolio_response_schema = self._resolve(
            document, portfolio_response["content"]["application/json"]["schema"]["items"]
        )
        assert set(portfolio_response_schema["properties"]) == {
            "id",
            "name",
            "asset_class",
            "subtype",
            "platform",
            "value",
            "currency",
        }
        assert portfolio_response_schema["properties"]["id"] == {
            "type": "string",
            "format": "uuid",
        }

        portfolio_analysis = document["paths"]["/api/portfolio-analysis"]["get"]["responses"]["200"]
        portfolio_analysis_schema = self._resolve(
            document, portfolio_analysis["content"]["application/json"]["schema"]
        )
        assert portfolio_analysis_schema["type"] == "object"
        assert set(portfolio_analysis_schema["properties"]) == {"total", "items"}
        assert portfolio_analysis_schema["properties"]["items"]["type"] == "array"

        budget = document["paths"]["/api/budget"]["put"]
        budget_schema = self._resolve(
            document, budget["requestBody"]["content"]["application/json"]["schema"]
        )
        assert budget_schema["type"] == "array"
        budget_item = self._resolve(document, budget_schema["items"])
        assert {"categoria", "cantidad", "tipo"} <= set(budget_item["properties"])

        fx = document["paths"]["/api/fx-rates"]["post"]
        fx_properties = self._resolve(
            document, fx["requestBody"]["content"]["application/json"]["schema"]
        )["properties"]
        assert {"quote_currency", "base_currency", "rate_date", "rate"} <= set(fx_properties)
        assert self._request_schema(document, "/api/fx-rates", "post")["required"] == ["rate"]
        assert (
            "rate"
            in self._resolve(
                document,
                document["paths"]["/api/fx-rates/{rate_id}"]["put"]["requestBody"]["content"][
                    "application/json"
                ]["schema"],
            )["properties"]
        )
        assert "200" in document["paths"]["/api/fx-rates"]["post"]["responses"]

        delete_account = document["paths"]["/api/account"]["delete"]
        delete_schema = self._resolve(
            document,
            delete_account["requestBody"]["content"]["application/json"]["schema"],
        )
        assert delete_schema["required"] == ["password"]
        assert set(delete_account["responses"]) == {"204", "400", "403", "409"}

        setup_path = document["paths"]["/api/auth/setup"]
        setup_get = self._resolve(
            document,
            setup_path["get"]["responses"]["200"]["content"]["application/json"]["schema"],
        )
        assert set(setup_get["properties"]) == {"needs_setup"}
        setup_post = self._request_schema(document, "/api/auth/setup", "post")
        assert set(setup_post["required"]) == {
            "display_name",
            "email",
            "password",
            "password_confirmation",
        }
        assert {"base_currency", "language"} <= set(setup_post["properties"])
        assert {"201", "400", "403", "409"} <= set(setup_path["post"]["responses"])

        upload = document["paths"]["/api/sections/{section_id}/imports/{account_id}"]["post"]
        upload_schema = self._resolve(
            document, upload["requestBody"]["content"]["multipart/form-data"]["schema"]
        )
        assert set(upload_schema["properties"]) == {"file"}
        assert upload_schema["required"] == ["file"]

        base = "/api/sections/{section_id}"
        uuid_type = {"type": "string", "format": "uuid"}
        date_type = {"type": "string", "format": "date"}
        price = self._request_schema(document, f"{base}/prices", "post")
        assert set(price["properties"]) == {"instrument_id", "close", "currency"}
        assert set(price["required"]) == {"instrument_id", "close"}
        assert price["properties"]["instrument_id"] == uuid_type
        assert price["properties"]["close"]["type"] == "string"
        assert "200" in document["paths"][f"{base}/prices"]["post"]["responses"]

        snapshot = self._request_schema(document, f"{base}/history", "post")
        assert set(snapshot["required"]) == {"account_id", "date", "value"}
        assert set(snapshot["properties"]) == {
            "account_id",
            "date",
            "value",
            "contribution",
            "earnings",
        }
        assert snapshot["properties"]["account_id"] == uuid_type
        parameters = document["paths"][f"{base}/history"]["get"]["parameters"]
        account_filter = next(
            parameter for parameter in parameters if parameter["name"] == "account_id"
        )
        assert account_filter["in"] == "query"
        assert account_filter["schema"] == uuid_type
        details = document["paths"][f"{base}/history/{{account_id}}/{{value_date}}"]
        snapshot_date = next(
            parameter
            for parameter in details["patch"]["parameters"]
            if parameter["name"] == "value_date"
        )
        assert snapshot_date["schema"] == date_type

        project = self._request_schema(document, f"{base}/projects", "post")
        assert set(project["required"]) == {"name", "start_date", "initial_capital"}
        assert {"expected_irr_percent", "tax_rate", "new_capital", "movements"} <= set(
            project["properties"]
        )
        assert "required" not in self._request_schema(
            document, f"{base}/projects/{{project_id}}", "patch"
        )

        price_response = self._resolve(
            document,
            document["paths"]["/api/sections/{section_id}/prices"]["get"]["responses"]["200"][
                "content"
            ]["application/json"]["schema"]["items"],
        )
        assert set(price_response["properties"]) == {
            "id",
            "instrument_id",
            "quoted_at",
            "close",
            "currency",
            "base_close",
            "base_currency",
            "fx_rate_to_base",
            "fx_rate_date",
            "fx_source",
            "source",
        }
        assert price_response["properties"]["close"]["type"] == "number"
        assert price_response["properties"]["base_close"]["type"] == "number"
        assert price_response["properties"]["fx_rate_to_base"]["type"] == "number"

        fetch = document["paths"]["/api/sections/{section_id}/prices/fetch"]["post"]
        assert "requestBody" not in fetch
        fetch_response = self._resolve(
            document,
            fetch["responses"]["200"]["content"]["application/json"]["schema"],
        )
        assert set(fetch_response["properties"]) == {"results"}
        fetch_item = self._resolve(document, fetch_response["properties"]["results"]["items"])
        assert fetch_item["properties"]["base_close"]["type"] == "number"
        assert fetch_item["properties"]["base_close"]["nullable"] is True
        assert fetch_item["properties"]["close"]["type"] == "number"
        assert fetch_item["properties"]["close"]["nullable"] is True

        stock_split = document["paths"]["/api/sections/{section_id}/splits"]
        assert "201" not in stock_split["post"]["responses"]
        split_request = self._resolve(
            document,
            stock_split["post"]["requestBody"]["content"]["application/json"]["schema"],
        )
        assert set(split_request["properties"]) == {
            "instrument_id",
            "effective_date",
            "ratio",
            "source",
        }
        assert set(split_request["required"]) == {
            "instrument_id",
            "effective_date",
            "ratio",
        }
        assert split_request["properties"]["instrument_id"] == uuid_type
        assert split_request["properties"]["effective_date"] == date_type
        assert split_request["properties"]["ratio"]["type"] == "string"
        split_delete = document["paths"][f"{base}/splits/{{split_id}}"]["delete"]
        split_parameter = next(
            parameter for parameter in split_delete["parameters"] if parameter["name"] == "split_id"
        )
        assert split_parameter["required"] is True
        assert split_parameter["schema"] == uuid_type
        split_response = self._resolve(
            document,
            stock_split["get"]["responses"]["200"]["content"]["application/json"]["schema"][
                "items"
            ],
        )
        assert set(split_response["properties"]) == {
            "id",
            "instrument_id",
            "effective_date",
            "ratio",
            "source",
        }
        assert split_response["properties"]["ratio"]["type"] == "number"

        performance_response = self._resolve(
            document,
            document["paths"]["/api/sections/{section_id}/performance"]["get"]["responses"]["200"][
                "content"
            ]["application/json"]["schema"],
        )
        assert set(performance_response["properties"]) == {
            "range",
            "account_id",
            "base_currency",
            "data",
        }
        performance_point = self._resolve(
            document, performance_response["properties"]["data"]["items"]
        )
        assert set(performance_point["properties"]) == {
            "date",
            "value",
            "invested",
            "pnl",
            "pnl_percent",
        }

        assert performance_point["properties"]["date"] == date_type
        for key in ("value", "invested", "pnl", "pnl_percent"):
            assert performance_point["properties"][key]["type"] == "number"

    def test_overview_summary_and_history_have_typed_response_contracts(self) -> None:
        output = Path(self._temp_schema())
        try:
            document = yaml.safe_load(output.read_text())
        finally:
            output.unlink(missing_ok=True)

        overview_ref = document["paths"]["/api/overview"]["get"]["responses"]["200"]["content"][
            "application/json"
        ]["schema"]
        assert overview_ref == {"$ref": "#/components/schemas/OverviewResponse"}
        overview_schema = self._resolve(document, overview_ref)
        assert overview_schema["type"] == "object"
        assert set(overview_schema["properties"]) == {"summary", "history"}
        assert set(overview_schema["required"]) == {"summary", "history"}

        summary_ref = overview_schema["properties"]["summary"]
        assert summary_ref == {"$ref": "#/components/schemas/SummaryResponse"}
        assert (
            document["paths"]["/api/summary"]["get"]["responses"]["200"]["content"][
                "application/json"
            ]["schema"]
            == summary_ref
        )

        history_list_schema = overview_schema["properties"]["history"]
        assert history_list_schema == {
            "type": "array",
            "items": {"$ref": "#/components/schemas/NetWorthHistoryPoint"},
        }
        assert (
            document["paths"]["/api/net-worth-history"]["get"]["responses"]["200"]["content"][
                "application/json"
            ]["schema"]
            == history_list_schema
        )

        summary_schema = self._resolve(document, summary_ref)
        summary_numeric_fields = {
            "total_savings",
            "total_investments",
            "total_real_estate",
            "net_worth",
            "net_worth_change",
            "total_interest",
        }
        expected_summary_fields = summary_numeric_fields | {
            "summary_sources",
            "summary_sources_scope",
            "source_breakdown",
        }
        assert set(summary_schema["properties"]) == expected_summary_fields
        assert set(summary_schema["required"]) == expected_summary_fields
        assert all(
            summary_schema["properties"][field]["type"] == "number"
            for field in summary_numeric_fields
        )
        assert summary_schema["properties"]["summary_sources"] == {
            "type": "array",
            "items": {"type": "string"},
        }
        scope_schema = self._resolve(
            document, summary_schema["properties"]["summary_sources_scope"]
        )
        assert scope_schema["type"] == "string"
        assert scope_schema["enum"] == ["personal", "installation"]
        breakdown_item = self._resolve(
            document, summary_schema["properties"]["source_breakdown"]["items"]
        )
        assert set(breakdown_item["properties"]) == {"key", "value", "included"}
        assert set(breakdown_item["required"]) == {"key", "value", "included"}
        assert breakdown_item["properties"]["key"]["type"] == "string"
        assert breakdown_item["properties"]["value"]["type"] == "number"
        assert breakdown_item["properties"]["included"]["type"] == "boolean"

        history_point = self._resolve(document, history_list_schema["items"])
        history_numeric_fields = {
            "ahorro",
            "ahorro_intereses",
            "balances",
            "balance_aportes",
            "inversiones",
            "total",
            "inv_aportes",
        }
        expected_history_fields = history_numeric_fields | {
            "fecha",
            "source_totals",
            "source_contributions",
        }
        assert set(history_point["properties"]) == expected_history_fields
        assert set(history_point["required"]) == expected_history_fields
        assert history_point["properties"]["fecha"] == {"type": "string"}
        assert all(
            history_point["properties"][field]["type"] == "number"
            for field in history_numeric_fields
        )
        for source_map_field in ("source_totals", "source_contributions"):
            source_map = history_point["properties"][source_map_field]
            assert source_map["type"] == "object"
            assert source_map["additionalProperties"]["type"] == "number"

    def test_workspace_section_routes_and_legacy_report_extensions(self) -> None:
        output = Path(self._temp_schema())
        try:
            document = yaml.safe_load(output.read_text())
        finally:
            output.unlink(missing_ok=True)
        paths = document["paths"]
        detail = paths["/api/sections/{section_id}"]
        assert {"204", "404", "409"} <= set(detail["delete"]["responses"])
        assert "201" in paths["/api/sections"]["post"]["responses"]
        assert "201" in paths["/api/sections/apply-starter-kit"]["post"]["responses"]
        for path, method in (
            ("/api/sections", "get"),
            ("/api/sections", "post"),
            ("/api/sections/{section_id}", "patch"),
            ("/api/sections/{section_id}/move-resource", "post"),
            ("/api/sections/reorder", "post"),
            ("/api/sections/apply-starter-kit", "post"),
            ("/api/auth/preferences", "patch"),
        ):
            assert "409" in paths[path][method]["responses"]
        for path, method in (
            ("/api/workspaces/shares", "post"),
            ("/api/workspaces/shares/{share_id}", "patch"),
            ("/api/workspaces/shares/{share_id}", "delete"),
        ):
            assert "404" in paths[path][method]["responses"]

        for path, method in (
            ("/api/sections", "post"),
            ("/api/workspaces/shares", "post"),
            ("/api/auth/preferences", "patch"),
            ("/api/installation/preferences", "patch"),
        ):
            invalid = paths[path][method]["responses"]["400"]["content"]["application/json"][
                "schema"
            ]
            types = {shape["type"] for shape in invalid["additionalProperties"]["anyOf"]}
            assert types == {"string", "array", "object"}
        installation = self._request_schema(document, "/api/installation/preferences", "patch")
        assert set(installation["properties"]) == {
            "default_language",
            "default_crowdfunding_tax_rate",
            "default_summary_sources",
            "default_starter_kit",
        }
        reorder = self._request_schema(document, "/api/sections/reorder", "post")
        assert reorder["properties"]["section_ids"]["items"] == {"type": "string", "format": "uuid"}
        assert set(
            self._request_schema(document, "/api/sections/{section_id}/move-resource", "post")[
                "required"
            ]
        ) == {"kind", "resource_id"}
        share = self._request_schema(document, "/api/workspaces/shares/{share_id}", "patch")
        assert share["properties"]["target_section_id"] == {
            "type": "string",
            "format": "uuid",
            "nullable": True,
        }
        session = document["components"]["schemas"]["UserSession"]
        assert "sections" in session["properties"]
        assert "needs_onboarding" in session["properties"]
        assert "default_starter_kit" in session["properties"]
        for component_name in ("ShareResource", "ShareResponse"):
            share_schema = document["components"]["schemas"][component_name]
            assert "required_instrument_kinds" in share_schema["properties"]
            assert "has_unavailable_importer" in share_schema["properties"]
        for component, field in (
            ("SummaryResponse", "overview_section_ids"),
            ("PortfolioAnalysisResponse", "portfolio_section_ids"),
        ):
            report = document["components"]["schemas"][component]
            extra = self._resolve(document, report["allOf"][0])
            assert field in extra["properties"]
            assert "section_breakdown" in extra["properties"]
        export_ref = paths["/api/account/export"]["get"]["responses"]["200"]["content"][
            "application/json"
        ]["schema"]
        assert export_ref == {"$ref": "#/components/schemas/WorkspaceExportResponse"}
        export_schema = self._resolve(document, export_ref)
        assert set(export_schema["properties"]) == {
            "format",
            "workspace",
            "summary",
            "sections",
            "preferences",
            "accounts",
            "account_snapshots",
            "instruments",
            "transactions",
            "market_prices",
            "stock_splits",
            "cashflow_projects",
            "manual_assets",
            "budget",
        }

    @staticmethod
    def _temp_schema() -> str:
        import tempfile

        handle = tempfile.NamedTemporaryFile(suffix=".yml", delete=False)
        handle.close()
        call_command("spectacular", file=handle.name, validate=True, fail_on_warn=True, verbosity=0)
        return handle.name

    @staticmethod
    def _resolve(document: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
        reference = schema.get("$ref")
        if not reference:
            return schema
        name = reference.rsplit("/", 1)[-1]
        return cast(dict[str, Any], document["components"]["schemas"][name])

    @classmethod
    def _request_schema(cls, document: dict[str, Any], path: str, method: str) -> dict[str, Any]:
        schema = document["paths"][path][method]["requestBody"]["content"]["application/json"][
            "schema"
        ]
        return cls._resolve(document, schema)
