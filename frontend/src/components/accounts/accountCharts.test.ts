import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import AccountMonthlyBars from "./AccountMonthlyBars.vue";
import AccountTrajectoryChart from "./AccountTrajectoryChart.vue";

describe("account chart components", () => {
  it("renders AccountTrajectoryChart across total, accounts, and breakdown modes", async () => {
    const wrapper = mount(AccountTrajectoryChart, {
      props: {
        labels: ["may 26", "jun 26"],
        values: [5000, 5700],
        series: [
          {
            key: "a1",
            label: "Principal",
            color: "#148a62",
            values: [2000, 2500],
          },
          {
            key: "a2",
            label: "Remunerada",
            color: "#3b679e",
            values: [3000, 3200],
          },
        ],
        breakdown: {
          capitalLabel: "Capital aportado",
          capitalColor: "#3b679e",
          capitalValues: [4995, 5690],
          gainLabel: "Intereses acumulados",
          gainColor: "#148a62",
          lossColor: "#c95151",
          gainValues: [5, 10],
        },
        mode: "total",
        totalLabel: "Saldo total",
        chartLabel: "Evolución de saldos",
      },
    });

    expect(wrapper.attributes("aria-label")).toBe("Evolución de saldos");
    expect(wrapper.find(".atc-total-line").exists()).toBe(true);

    await wrapper.trigger("keydown", { key: "ArrowLeft" });
    expect(wrapper.emitted("hover")?.[0]).toEqual([0]);

    await wrapper.setProps({ mode: "accounts" });
    expect(wrapper.findAll(".atc-comp-area")).toHaveLength(2);

    await wrapper.setProps({ mode: "breakdown" });
    expect(wrapper.find(".atc-gain-band").exists()).toBe(true);
    expect(wrapper.find(".atc-capital-line").exists()).toBe(true);
    wrapper.unmount();
  });

  it("renders AccountMonthlyBars with stacked positive/negative segments and average pill", async () => {
    const wrapper = mount(AccountMonthlyBars, {
      props: {
        labels: ["may 26", "jun 26"],
        values: [20, -10],
        series: [
          { key: "a1", label: "Indexados", color: "#3b679e", values: [40, 20] },
          {
            key: "a2",
            label: "Gestionada",
            color: "#7a66b8",
            values: [-20, -30],
          },
        ],
        selectedIndex: 1,
        selectedMonth: "Junio de 2026",
        chartLabel: "Ganancias y pérdidas",
        averagePrefix: "Media",
      },
    });

    expect(wrapper.attributes("aria-label")).toBe(
      "Ganancias y pérdidas (Junio de 2026)",
    );
    expect(wrapper.find(".amb-avg-pill").exists()).toBe(true);
    const cols = wrapper.findAll(".amb-col");
    expect(cols).toHaveLength(2);

    await cols[0].trigger("pointerenter");
    expect(wrapper.emitted("preview")?.[0]).toEqual([0]);

    await cols[0].trigger("click");
    expect(wrapper.emitted("select")?.[0]).toEqual([0]);
    wrapper.unmount();
  });
});
