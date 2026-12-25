import { mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import FundPerformanceChart from "./FundPerformanceChart.vue";

const chartInstances: Array<{
  canvas: HTMLCanvasElement;
  config: Record<string, unknown>;
  data: Record<string, unknown>;
  options: Record<string, unknown>;
  update: ReturnType<typeof vi.fn>;
  destroy: ReturnType<typeof vi.fn>;
}> = [];

vi.mock("chart.js", () => {
  class MockChart {
    static register = vi.fn();
    canvas: HTMLCanvasElement;
    config: Record<string, unknown>;
    data: Record<string, unknown>;
    options: Record<string, unknown>;
    update = vi.fn();
    destroy = vi.fn();

    constructor(canvas: HTMLCanvasElement, config: Record<string, unknown>) {
      this.canvas = canvas;
      this.config = config;
      this.data = (config.data as Record<string, unknown>) ?? {};
      this.options = (config.options as Record<string, unknown>) ?? {};
      chartInstances.push(this);
    }
  }
  return {
    Chart: MockChart,
    CategoryScale: {},
    Filler: {},
    Legend: {},
    LineController: {},
    LineElement: {},
    LinearScale: {},
    PointElement: {},
    Tooltip: {},
  };
});

describe("FundPerformanceChart rendering optimizations", () => {
  beforeEach(() => {
    chartInstances.length = 0;
    HTMLCanvasElement.prototype.getContext = vi.fn(() => ({
      canvas: { clientHeight: 250 },
      createLinearGradient: () => ({ addColorStop: vi.fn() }),
    })) as unknown as typeof HTMLCanvasElement.prototype.getContext;
  });

  it("uses 180ms animation duration and updates the Chart.js instance in place on range/mode changes", async () => {
    const initialPoints = [
      {
        date: "2026-01-01",
        value: 1000,
        invested: 1000,
        pnl: 0,
        pnl_percent: 0,
      },
      {
        date: "2026-06-01",
        value: 1200,
        invested: 1000,
        pnl: 200,
        pnl_percent: 20,
      },
    ];
    const wrapper = mount(FundPerformanceChart, {
      props: { points: initialPoints, mode: "value" },
    });

    expect(chartInstances).toHaveLength(1);
    expect(chartInstances[0].options.animation).toEqual({ duration: 180 });
    expect(chartInstances[0].data.datasets).toHaveLength(2);
    expect(
      (chartInstances[0].options.plugins as { legend: { display: boolean } })
        .legend.display,
    ).toBe(true);
    expect(chartInstances[0].destroy).not.toHaveBeenCalled();

    // Changing mode (2 -> 1 datasets) updates the existing Chart instance in place without destroying it.
    await wrapper.setProps({
      mode: "return",
      points: [
        ...initialPoints,
        {
          date: "2026-07-01",
          value: 1300,
          invested: 1000,
          pnl: 300,
          pnl_percent: 30,
        },
      ],
    });

    expect(chartInstances).toHaveLength(1);
    expect(chartInstances[0].destroy).not.toHaveBeenCalled();
    expect(chartInstances[0].data.datasets).toHaveLength(1);
    expect(
      (chartInstances[0].options.plugins as { legend: { display: boolean } })
        .legend.display,
    ).toBe(false);
    expect(chartInstances[0].update).toHaveBeenCalledTimes(1);

    // Switching back to value mode (1 -> 2 datasets) keeps reusing the same instance.
    await wrapper.setProps({ mode: "value" });
    expect(chartInstances).toHaveLength(1);
    expect(chartInstances[0].data.datasets).toHaveLength(2);
    expect(
      (chartInstances[0].options.plugins as { legend: { display: boolean } })
        .legend.display,
    ).toBe(true);
    expect(chartInstances[0].update).toHaveBeenCalledTimes(2);

    wrapper.unmount();
    expect(chartInstances[0].destroy).toHaveBeenCalledTimes(1);
  });

  it("updates without animation on theme changes", async () => {
    const shell = document.createElement("div");
    shell.className = "app-shell";
    shell.setAttribute("data-theme", "light");
    document.body.appendChild(shell);

    const wrapper = mount(FundPerformanceChart, {
      attachTo: shell,
      props: {
        points: [
          {
            date: "2026-01-01",
            value: 1000,
            invested: 1000,
            pnl: 0,
            pnl_percent: 0,
          },
          {
            date: "2026-06-01",
            value: 1200,
            invested: 1000,
            pnl: 200,
            pnl_percent: 20,
          },
        ],
        mode: "value",
      },
    });

    try {
      shell.setAttribute("data-theme", "dark");
      await Promise.resolve();
      expect(chartInstances).toHaveLength(1);
      expect(chartInstances[0].options.animation).toBe(false);
      expect(chartInstances[0].update).toHaveBeenCalledWith("none");
    } finally {
      wrapper.unmount();
      shell.remove();
    }
  });
});
