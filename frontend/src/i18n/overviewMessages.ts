import { balanceChartMessages } from "./balanceChartMessages";
import { defineMessageCatalog } from "./catalog";
import { overviewSourcesMessages } from "./overviewSourcesMessages";

export const overviewMessages = defineMessageCatalog(
  {
    overview: {
      loading: "Loading overview",
      netWorth: "Net worth",
      netWorthInfo: "How net worth is calculated",
      netWorthSource:
        "Calculated from manual savings accounts, manual balances and crowdfunding",
      netWorthSourceDynamic: "Calculated from {sources}",
      netWorthSourceEmpty: "No sources are included in this overview",
      changeInPeriod: "{change} over {period}",
      composition: "Composition",
      currentDistribution: "Current allocation",
      trajectory: "Trajectory",
      netWorthEvolution: "Net worth over time",
      totalNetWorth: "Total net worth",
      compositionHistoryAria: "Net worth and its composition over time",
      workspaceData: "Workspace data",
      periodAria: balanceChartMessages.en.overview.periodAria,
      start: "Start",
      current: "Current",
      variation: "Change",
      periodReading: "Period overview",
      essentials: balanceChartMessages.en.overview.essentials,
      accumulatedInterest: "Accumulated interest",
      recordedHistory: "Recorded history",
      largestBlock: "Largest category",
      ofNetWorth: "{share} of net worth",
      upcomingMaturity: "Upcoming maturity",
      nextThreeMonths: "Next 3 months",
      noUpcomingMaturity: "None",
      crowdfundingExcluded: "Crowdfunding excluded from the overview",
      maturesOn: "Matures on {date}",
      periods: {
        sixMonths: "6 months",
        oneYear: "1 year",
        twoYears: "2 years",
        all: "All",
      },
      allocation: {
        savings: "Savings",
        investments: "Investments",
        realEstate: "Crowdfunding",
      },
      sources: overviewSourcesMessages.en.overview.sources,
      noHistory: {
        title: "No history yet",
        description: "Add monthly balances to see how your net worth changes.",
      },
      monthly: {
        chartLabel: "Monthly net worth change for visible components",
        eyebrow: "Monthly pulse",
        title: "Monthly net worth change",
        description:
          "Changes recorded in Savings, Balances and Crowdfunding · {period}",
        balancePnl: "Balance P&L",
        previousMonth: "Previous month",
        nextMonth: "Next month",
        savingsAndMovements: "Savings and net movements",
        interest: "Interest",
        selectSeries: balanceChartMessages.en.overview.monthly.selectSeries,
        positiveMonths: "{positive} of {count} positive months",
        pnlEffect: "P&L effect over the period",
        emptyTitle: "A second monthly close is needed",
        emptyDescription:
          "Add Savings and Balance closes to calculate the change between months.",
      },
      errors: {
        title: "Unable to load your overview",
        load: "Unable to load the overview",
      },
    },
  },
  {
    overview: {
      loading: "Cargando resumen",
      netWorth: "Patrimonio neto",
      netWorthInfo: "Cómo se calcula el patrimonio neto",
      netWorthSource:
        "Calculado con cuentas de ahorro manuales, balances manuales y crowdfunding",
      netWorthSourceDynamic: "Calculado con {sources}",
      netWorthSourceEmpty: "No hay fuentes incluidas en este resumen",
      changeInPeriod: "{change} en {period}",
      composition: "Composición",
      currentDistribution: "Distribución actual",
      trajectory: "Trayectoria",
      netWorthEvolution: "Evolución del patrimonio",
      totalNetWorth: "Patrimonio total",
      compositionHistoryAria:
        "Patrimonio y su composición a lo largo del tiempo",
      workspaceData: "Datos del workspace",
      periodAria: balanceChartMessages["es-ES"].overview.periodAria,
      start: "Inicio",
      current: "Actual",
      variation: "Variación",
      periodReading: "Lectura del periodo",
      essentials: balanceChartMessages["es-ES"].overview.essentials,
      accumulatedInterest: "Intereses acumulados",
      recordedHistory: "Histórico registrado",
      largestBlock: "Mayor bloque",
      ofNetWorth: "{share} del patrimonio",
      upcomingMaturity: "Próximo vencimiento",
      nextThreeMonths: "Próximos 3 meses",
      noUpcomingMaturity: "Ninguno",
      crowdfundingExcluded: "Crowdfunding fuera del resumen",
      maturesOn: "Finaliza el {date}",
      periods: {
        sixMonths: "6 meses",
        oneYear: "1 año",
        twoYears: "2 años",
        all: "Todo",
      },
      allocation: {
        savings: "Ahorro",
        investments: "Inversiones",
        realEstate: "Crowdfunding",
      },
      sources: overviewSourcesMessages["es-ES"].overview.sources,
      noHistory: {
        title: "Aún no hay histórico",
        description:
          "Añade saldos mensuales para ver cómo evoluciona tu patrimonio.",
      },
      monthly: {
        chartLabel:
          "Variación mensual del patrimonio de los componentes visibles",
        eyebrow: "Pulso mensual",
        title: "Variación de patrimonio mensual",
        description:
          "Cambios registrados en Ahorro, Balances y Crowdfunding · {period}",
        balancePnl: "P&L de balances",
        previousMonth: "Mes anterior",
        nextMonth: "Mes siguiente",
        savingsAndMovements: "Ahorro y movimientos netos",
        interest: "Intereses",
        selectSeries:
          balanceChartMessages["es-ES"].overview.monthly.selectSeries,
        positiveMonths: "{positive} de {count} meses en positivo",
        pnlEffect: "Efecto P&L del periodo",
        emptyTitle: "Falta un segundo cierre mensual",
        emptyDescription:
          "Añade cierres de Ahorro y Balances para calcular la variación entre meses.",
      },
      errors: {
        title: "No se pudo cargar tu resumen",
        load: "No se pudo cargar el resumen",
      },
    },
  },
);
