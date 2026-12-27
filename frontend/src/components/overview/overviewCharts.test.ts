import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import MonthlyPulseChart from "./MonthlyPulseChart.vue";
import WealthTrajectoryChart from "./WealthTrajectoryChart.vue";
import { splitCurrencyParts } from "./overviewPalette";

describe("overview components", () => {
  it("splits localized currency into integer and fractional parts for ES and EN", () => {
    const es = splitCurrencyParts(12345.67, "es-ES", "EUR");
    expect(es.integer).toContain("12");
    expect(es.decimal).toBe(",67");
    expect(es.suffix).toContain("€");

    const en = splitCurrencyParts(12345.67, "en", "EUR");
    expect(en.prefix).toBe("€");
    expect(en.integer).toBe("12,345");
    expect(en.decimal).toBe(".67");
  });

  it("renders WealthTrajectoryChart in total and composition modes and handles keyboard scrubbing", async () => {
    const wrapper = mount(WealthTrajectoryChart, {
      props: {
        labels: ["ene 25", "feb 25", "mar 25"],
        values: [1000, 1250, 1400],
        series: [
          {
            key: "savings",
            label: "Ahorro",
            color: "#148a62",
            values: [600, 750, 800],
          },
          {
            key: "stocks",
            label: "Acciones",
            color: "#c6822c",
            values: [400, 500, 600],
          },
        ],
        mode: "total",
        totalLabel: "Patrimonio total",
        chartLabel: "Evolución",
      },
    });

    const initialPath = wrapper.get(".wt-total-line").attributes("d");
    expect(wrapper.get(".wt-layer--total").classes()).toContain("is-active");
    expect(wrapper.get(".wt-layer--composition").classes()).not.toContain(
      "is-active",
    );

    await wrapper.trigger("keydown", { key: "ArrowLeft" });
    expect(wrapper.emitted("hover")?.[0]).toEqual([1]);

    await wrapper.trigger("keydown", { key: "Escape" });
    expect(wrapper.emitted("hover")?.[1]).toEqual([null]);

    await wrapper.setProps({ mode: "composition" });
    expect(wrapper.findAll(".wt-comp-area")).toHaveLength(2);
    expect(wrapper.get(".wt-layer--composition").classes()).toContain(
      "is-active",
    );
    expect(wrapper.get(".wt-total-line").attributes("d")).toBe(initialPath);

    await wrapper.setProps({ highlightedKey: "savings" });
    const bands = wrapper.findAll(".wt-comp-band");
    expect(bands[0].classes()).toContain("is-highlighted");
    expect(bands[1].classes()).toContain("is-dimmed");
    wrapper.unmount();
  });

  it("clamps stacked overview composition curves so upper sources never cross below lower ones", () => {
    const wrapper = mount(WealthTrajectoryChart, {
      props: {
        labels: ["dic 25", "ene 26", "feb 26", "mar 26", "abr 26"],
        values: [5000, 4800, 2000, 2000, 2000],
        series: [
          {
            key: "stocks",
            label: "Acciones",
            color: "#c6822c",
            values: [3000, 2800, 0, 0, 0],
          },
          {
            key: "savings",
            label: "Ahorro",
            color: "#148a62",
            values: [2000, 2000, 2000, 2000, 2000],
          },
        ],
        mode: "composition",
        totalLabel: "Patrimonio total",
        chartLabel: "Evolución",
      },
    });

    const areas = wrapper.findAll(".wt-comp-area");
    expect(areas).toHaveLength(2);
    const firstY = (d: string) =>
      Number(d.match(/^M\s+[\d.-]+\s+([\d.-]+)/)?.[1]);
    const lowerTopY = firstY(areas[0].attributes("d") ?? "");
    const upperYCoords = [
      ...(areas[1].attributes("d") ?? "").matchAll(/[MLC]\s*([^MLCZ]+)/g),
    ]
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

  it("renders MonthlyPulseChart stacked positive/negative segments and emits select and preview", async () => {
    const wrapper = mount(MonthlyPulseChart, {
      props: {
        labels: ["feb 25", "mar 25"],
        values: [110, -40],
        series: [
          { key: "savings", label: "Ahorro", values: [80, -60] },
          { key: "interest", label: "Intereses", values: [10, 10] },
          { key: "pnl", label: "P&L", values: [20, 10] },
        ],
        selectedIndex: 1,
        selectedMonth: "marzo de 2025",
        chartLabel: "Variación mensual",
        averagePrefix: "Media",
      },
    });

    const cols = wrapper.findAll(".mp-col");
    expect(cols).toHaveLength(2);
    expect(wrapper.attributes("aria-label")).toBe(
      "Variación mensual (marzo de 2025)",
    );
    expect(wrapper.find(".mp-avg-line").exists()).toBe(true);
    expect(wrapper.find(".mp-avg-pill").exists()).toBe(true);

    await cols[0].trigger("pointerenter");
    expect(wrapper.emitted("preview")?.[0]).toEqual([0]);

    await cols[0].trigger("click");
    expect(wrapper.emitted("select")?.[0]).toEqual([0]);

    await wrapper.trigger("keydown", { key: "ArrowLeft" });
    expect(wrapper.emitted("select")?.[1]).toEqual([0]);
    wrapper.unmount();
  });
});
