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
    const totalLine = wrapper.get(".atc-total-line");
    const initialPath = totalLine.attributes("d");
    expect(wrapper.get(".atc-layer--total").classes()).toContain("is-active");
    expect(wrapper.get(".atc-layer--accounts").classes()).not.toContain(
      "is-active",
    );

    await wrapper.trigger("keydown", { key: "ArrowLeft" });
    expect(wrapper.emitted("hover")?.[0]).toEqual([0]);

    await wrapper.setProps({ mode: "accounts" });
    expect(wrapper.findAll(".atc-comp-area")).toHaveLength(2);
    expect(wrapper.get(".atc-layer--accounts").classes()).toContain(
      "is-active",
    );
    expect(wrapper.get(".atc-total-line").attributes("d")).toBe(initialPath);

    await wrapper.setProps({ highlightedKey: "a2" });
    const bands = wrapper.findAll(".atc-comp-band");
    // Largest account (a2) is stacked at the bottom (index 0)
    expect(bands[0].classes()).toContain("is-highlighted");
    expect(bands[1].classes()).toContain("is-dimmed");

    await wrapper.setProps({ mode: "breakdown", highlightedKey: null });
    expect(wrapper.find(".atc-gain-band").exists()).toBe(true);
    expect(wrapper.find(".atc-capital-line").exists()).toBe(true);
    expect(wrapper.get(".atc-layer--breakdown").classes()).toContain(
      "is-active",
    );
    expect(wrapper.get(".atc-total-line").attributes("d")).toBe(initialPath);
    wrapper.unmount();
  });

  it("clamps stacked monotone curves so upper accounts never cross below lower accounts", () => {
    const wrapper = mount(AccountTrajectoryChart, {
      props: {
        labels: ["dic 25", "ene 26", "feb 26", "mar 26", "abr 26"],
        values: [5000, 4800, 2000, 2000, 2000],
        series: [
          {
            key: "drop",
            label: "Cuenta temporal",
            color: "#c6822c",
            values: [3000, 2800, 0, 0, 0],
          },
          {
            key: "steady",
            label: "Principal",
            color: "#3b679e",
            values: [2000, 2000, 2000, 2000, 2000],
          },
        ],
        mode: "accounts",
        totalLabel: "Saldo total",
        chartLabel: "Evolución de saldos",
      },
    });

    // Bottom steady account sits at y = yFor(2000); upper dropping account must never dip below it.
    const areas = wrapper.findAll(".atc-comp-area");
    expect(areas).toHaveLength(2);
    const upperBandPath = areas[1].attributes("d") ?? "";
    const lowerBandPath = areas[0].attributes("d") ?? "";
    const firstY = (d: string) =>
      Number(d.match(/^M\s+[\d.-]+\s+([\d.-]+)/)?.[1]);
    const lowerTopY = firstY(lowerBandPath);
    const upperYCoords = [...upperBandPath.matchAll(/[MLC]\s*([^MLCZ]+)/g)]
      .flatMap((m) =>
        m[1]
          .trim()
          .split(/[\s,]+/)
          .map(Number),
      )
      .filter((_, idx) => idx % 2 === 1);
    expect(Math.max(...upperYCoords)).toBeLessThanOrEqual(lowerTopY + 0.01);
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
