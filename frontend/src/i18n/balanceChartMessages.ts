import { defineMessageCatalog } from "./catalog";

export const balanceChartMessages = defineMessageCatalog(
  {
    overview: {
      periodAria: "Net worth trend period",
      essentials: "Key figures",
      monthly: {
        selectSeries: "Select an item in the legend to show the chart.",
      },
    },
    savings: {
      accounts: {
        columnOwner: "Owner",
        columnActions: "Actions",
        numberedOwner: "Owner {number}",
        unnamedOwner: "Unnamed owner",
      },
    },
    shared: {
      allocationChart: {
        aria: "Net worth allocation across {count} categories",
      },
      accountSnapshotChart: {
        total: "Total: {value}",
        balanceAria: "Account value over time",
        pnlAria: "Monthly profit and loss by account",
        interestAria: "Monthly interest by account",
      },
      monthlyVariationChart: {
        chartAria: "{label}. Use the arrow keys to select a month.",
        average: "Monthly average · {amount}",
      },
      lineChart: {
        aria: "Values over time",
      },
      balanceChartMode: {
        aria: "Chart view mode",
        byAccount: "By account",
        capitalVsGains: "Capital & gains",
        contributedCapital: "Contributed capital",
        accumulatedInterest: "Accumulated interest",
        accumulatedPnl: "Accumulated P&L",
      },
      dataTable: {
        empty: "There is no data yet.",
      },
    },
  },
  {
    overview: {
      periodAria: "Periodo de evolución del patrimonio",
      essentials: "Lo esencial",
      monthly: {
        selectSeries: "Activa un elemento de la leyenda para ver el gráfico.",
      },
    },
    savings: {
      accounts: {
        columnOwner: "Titular",
        columnActions: "Acciones",
        numberedOwner: "Titular {number}",
        unnamedOwner: "Titular sin nombre",
      },
    },
    shared: {
      allocationChart: {
        aria: "Distribución del patrimonio entre {count} categorías",
      },
      accountSnapshotChart: {
        total: "Total: {value}",
        balanceAria: "Evolución del valor por cuenta",
        pnlAria: "Ganancias y pérdidas mensuales por cuenta",
        interestAria: "Intereses mensuales por cuenta",
      },
      monthlyVariationChart: {
        chartAria: "{label}. Usa las flechas para seleccionar un mes.",
        average: "Media mensual · {amount}",
      },
      lineChart: {
        aria: "Evolución de los valores en el tiempo",
      },
      balanceChartMode: {
        aria: "Modo de visualización del gráfico",
        byAccount: "Por cuenta",
        capitalVsGains: "Capital y ganancias",
        contributedCapital: "Capital aportado",
        accumulatedInterest: "Intereses acumulados",
        accumulatedPnl: "P&L acumulado",
      },
      dataTable: {
        empty: "Todavía no hay datos.",
      },
    },
  },
);
