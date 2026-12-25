import { mount } from "@vue/test-utils";
import type { Chart, TooltipModel } from "chart.js";
import { describe, expect, it } from "vitest";
import ChartTooltip from "./ChartTooltip.vue";
import {
  clearExternalTooltip,
  createExternalTooltipHandler,
} from "./externalChartTooltip";

describe("ChartTooltip", () => {
  it("renders title, headline, accent bar, rows, and footer with semantic tones", () => {
    const wrapper = mount(ChartTooltip, {
      props: {
        title: "23 dic 2026",
        headline: "+12,40 %",
        headlineTone: "positive",
        accentColor: "#148a62",
        leftPercent: 72,
        topPx: 14,
        alignRight: true,
        rows: [
          {
            key: "value",
            label: "Valor de cartera",
            value: "12.500,00 €",
            color: "#148a62",
          },
          {
            key: "invested",
            label: "Capital aportado",
            value: "11.120,00 €",
            color: "#6b7871",
            dashed: true,
          },
        ],
        footer: {
          label: "P&L",
          value: "+1.380,00 €",
          tone: "positive",
        },
      },
    });

    const tip = wrapper.find(".fz-chart-tip");
    expect(tip.exists()).toBe(true);
    expect(tip.classes()).toContain("has-accent");
    expect(tip.classes()).toContain("is-right");
    expect(wrapper.find(".fz-tip-title").text()).toBe("23 dic 2026");
    expect(wrapper.find(".fz-tip-headline").text()).toBe("+12,40 %");
    expect(wrapper.find(".fz-tip-headline").classes()).toContain("is-positive");

    const rows = wrapper.findAll(".fz-tip-row");
    expect(rows).toHaveLength(2);
    expect(rows[1].find(".fz-tip-dot").classes()).toContain("is-dashed");
    expect(wrapper.find(".fz-tip-foot .fz-tip-val").text()).toBe("+1.380,00 €");
    expect(wrapper.find(".fz-tip-foot .fz-tip-val").classes()).toContain(
      "is-positive",
    );
  });

  it("clamps horizontal positioning within safe container bounds", () => {
    const wrapper = mount(ChartTooltip, {
      props: {
        title: "23 dic 2026",
        leftPercent: 1,
      },
    });

    expect(wrapper.find(".fz-chart-tip").attributes("style")).toContain(
      "left: 6%",
    );
  });
});

describe("externalChartTooltip", () => {
  it("renders, flips, hides, and cleans up unified Chart.js tooltips safely", () => {
    const parent = document.createElement("div");
    const canvas = document.createElement("canvas");
    parent.appendChild(canvas);

    const handler = createExternalTooltipHandler(() => ({
      title: "<b>23 dic 2026</b>",
      headline: "1.0842 USD",
      accentColor: "#6c5ce7",
      rows: [
        {
          key: "capital",
          label: "Capital",
          value: "1.000,00 €",
          color: "#64746c",
          dashed: true,
        },
      ],
      footer: {
        label: "P&L",
        value: "−15,00 €",
        tone: "negative",
      },
    }));

    const chart = { canvas, width: 400, height: 240 } as unknown as Chart;

    handler({
      chart,
      tooltip: {
        opacity: 1,
        caretX: 300,
        caretY: 120,
      } as unknown as TooltipModel<"line" | "bar">,
    });

    const node = parent.querySelector<HTMLDivElement>(".fz-chart-tip");
    expect(node).not.toBeNull();
    expect(node?.style.opacity).toBe("1");
    expect(node?.classList.contains("is-right")).toBe(true);
    expect(node?.classList.contains("has-accent")).toBe(true);
    expect(node?.querySelector(".fz-tip-title")?.textContent).toBe(
      "<b>23 dic 2026</b>",
    );
    expect(node?.querySelector("b")).toBeNull();
    expect(
      node?.querySelector(".fz-tip-dot")?.classList.contains("is-dashed"),
    ).toBe(true);
    expect(
      node
        ?.querySelector(".fz-tip-foot .fz-tip-val")
        ?.classList.contains("is-negative"),
    ).toBe(true);

    handler({
      chart,
      tooltip: {
        opacity: 0,
        caretX: 300,
        caretY: 120,
      } as unknown as TooltipModel<"line" | "bar">,
    });
    expect(node?.style.opacity).toBe("0");

    clearExternalTooltip(canvas);
    expect(parent.querySelector(".fz-chart-tip")).toBeNull();
  });
});
