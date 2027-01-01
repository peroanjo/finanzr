from django.urls import path

from .admin_users import user_detail, users
from .analysis_views import portfolio_analysis
from .analytics_views import (
    analytics_benchmark_detail,
    analytics_benchmarks,
    analytics_board_detail,
    analytics_board_execute,
    analytics_boards,
    analytics_catalog,
    analytics_query,
    analytics_widget_detail,
    analytics_widget_execute,
    analytics_widget_reorder,
    analytics_widgets,
)
from .auth import (
    accept_invitation,
    change_password,
    csrf,
    invite,
    login_view,
    logout_view,
    me,
    password_reset_confirm,
    password_reset_request,
    select_workspace,
    setup_view,
    update_account,
    update_installation_preferences,
    update_preferences,
)
from .budget_views import budget
from .fx_views import (
    fetch_fx_rates,
    fx_convert,
    fx_exposure,
    fx_rate_chart,
    fx_rate_detail,
    fx_rates,
)
from .overview_views import net_worth_history, overview, summary
from .portfolio_views import portfolio, portfolio_detail
from .privacy import audit_events, delete_account, export_account
from .section_balance_views import (
    section_balance_history,
    section_balance_snapshot,
)
from .section_cashflow_views import (
    section_cashflow_project,
    section_cashflow_projects,
)
from .section_traded_market_views import (
    section_traded_chart,
    section_traded_fetch_prices,
    section_traded_price,
    section_traded_prices,
    section_traded_split,
    section_traded_splits,
)
from .section_traded_views import (
    section_account,
    section_accounts,
    section_traded_analysis,
    section_traded_import,
    section_traded_importers,
    section_traded_instrument,
    section_traded_instruments,
    section_traded_performance,
    section_traded_transaction,
    section_traded_transactions,
)
from .section_views import (
    section_apply_starter_kit,
    section_detail,
    section_move_resource,
    section_reorder,
    section_templates,
    sections,
)
from .uploads import catalog
from .version_status import version_status
from .workspace_views import (
    create_workspace,
    invitation_detail,
    member_detail,
    share_detail,
    shares,
    workspace_settings,
)

urlpatterns = [
    path("sections", sections),
    path("sections/reorder", section_reorder),
    path("sections/apply-starter-kit", section_apply_starter_kit),
    path("sections/<uuid:section_id>", section_detail),
    path("sections/<uuid:section_id>/move-resource", section_move_resource),
    path("sections/<uuid:section_id>/accounts", section_accounts),
    path("sections/<uuid:section_id>/accounts/<uuid:account_id>", section_account),
    path("sections/<uuid:section_id>/instruments", section_traded_instruments),
    path("sections/<uuid:section_id>/instruments/<uuid:instrument_id>", section_traded_instrument),
    path("sections/<uuid:section_id>/transactions", section_traded_transactions),
    path(
        "sections/<uuid:section_id>/transactions/<uuid:transaction_id>", section_traded_transaction
    ),
    path("sections/<uuid:section_id>/prices", section_traded_prices),
    path("sections/<uuid:section_id>/prices/fetch", section_traded_fetch_prices),
    path("sections/<uuid:section_id>/prices/<uuid:instrument_id>", section_traded_price),
    path("sections/<uuid:section_id>/splits", section_traded_splits),
    path("sections/<uuid:section_id>/splits/<uuid:split_id>", section_traded_split),
    path("sections/<uuid:section_id>/analysis", section_traded_analysis),
    path("sections/<uuid:section_id>/performance", section_traded_performance),
    path("sections/<uuid:section_id>/chart/<uuid:instrument_id>", section_traded_chart),
    path("sections/<uuid:section_id>/importers", section_traded_importers),
    path("sections/<uuid:section_id>/imports/<uuid:account_id>", section_traded_import),
    path("sections/<uuid:section_id>/history", section_balance_history),
    path(
        "sections/<uuid:section_id>/history/<uuid:account_id>/<str:value_date>",
        section_balance_snapshot,
    ),
    path("sections/<uuid:section_id>/projects", section_cashflow_projects),
    path("sections/<uuid:section_id>/projects/<uuid:project_id>", section_cashflow_project),
    path("section-templates", section_templates),
    path("analytics/catalog", analytics_catalog),
    path("analytics/benchmarks", analytics_benchmarks),
    path("analytics/benchmarks/<uuid:benchmark_id>", analytics_benchmark_detail),
    path("analytics/query", analytics_query),
    path("analytics/boards", analytics_boards),
    path("analytics/boards/<uuid:board_id>", analytics_board_detail),
    path("analytics/boards/<uuid:board_id>/execute", analytics_board_execute),
    path("analytics/boards/<uuid:board_id>/widgets", analytics_widgets),
    path("analytics/boards/<uuid:board_id>/widgets/reorder", analytics_widget_reorder),
    path("analytics/boards/<uuid:board_id>/widgets/<uuid:widget_id>", analytics_widget_detail),
    path(
        "analytics/boards/<uuid:board_id>/widgets/<uuid:widget_id>/execute",
        analytics_widget_execute,
    ),
    path("workspaces", create_workspace),
    path("workspaces/settings", workspace_settings),
    path("workspaces/members/<uuid:member_id>", member_detail),
    path("workspaces/invitations/<uuid:invitation_id>", invitation_detail),
    path("workspaces/shares", shares),
    path("workspaces/shares/<uuid:share_id>", share_detail),
    path("installation/version", version_status),
    path("auth/csrf", csrf),
    path("auth/setup", setup_view),
    path("auth/login", login_view),
    path("auth/logout", logout_view),
    path("auth/me", me),
    path("auth/preferences", update_preferences),
    path("auth/account", update_account),
    path("auth/password", change_password),
    path("auth/password-reset", password_reset_request),
    path("auth/password-reset/confirm", password_reset_confirm),
    path("administration/users", users),
    path("administration/users/<uuid:user_id>", user_detail),
    path("installation/preferences", update_installation_preferences),
    path("workspaces/current", select_workspace),
    path("workspaces/invitations", invite),
    path("workspaces/invitations/accept", accept_invitation),
    path("account/export", export_account),
    path("account", delete_account),
    path("audit-events", audit_events),
    path("importers", catalog),
    path("overview", overview),
    path("summary", summary),
    path("net-worth-history", net_worth_history),
    path("portfolio", portfolio),
    path("portfolio/<uuid:asset_id>", portfolio_detail),
    path("portfolio-analysis", portfolio_analysis),
    path("budget", budget),
    path("fx-rates", fx_rates),
    path("fx-rates/<uuid:rate_id>", fx_rate_detail),
    path("fx-rates/fetch", fetch_fx_rates),
    path("fx-rates/chart", fx_rate_chart),
    path("fx-rates/convert", fx_convert),
    path("fx-rates/exposure", fx_exposure),
]
