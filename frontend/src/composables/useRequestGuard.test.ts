import { effectScope } from "vue";
import { describe, expect, it } from "vitest";
import { useRequestGuard } from "./useRequestGuard";

describe("useRequestGuard", () => {
  it("only accepts the latest request and invalidates it on disposal", () => {
    const scope = effectScope();
    const guard = scope.run(useRequestGuard)!;
    const previous = guard.start();
    const latest = guard.start();

    expect(previous()).toBe(false);
    expect(latest()).toBe(true);
    scope.stop();
    expect(latest()).toBe(false);
  });

  it("invalidates child requests when their dashboard is superseded", () => {
    const scope = effectScope();
    scope.run(() => {
      const dashboard = useRequestGuard();
      const chart = useRequestGuard();
      const performance = useRequestGuard();
      const dashboardIsCurrent = dashboard.start();
      const chartIsCurrent = chart.start(dashboardIsCurrent);
      const performanceIsCurrent = performance.start(dashboardIsCurrent);

      chart.invalidate();
      expect(chartIsCurrent()).toBe(false);
      expect(performanceIsCurrent()).toBe(true);
      expect(dashboardIsCurrent()).toBe(true);

      const latestChart = chart.start(dashboard.capture());
      expect(latestChart()).toBe(true);
      dashboard.start();
      expect(latestChart()).toBe(false);
      expect(performanceIsCurrent()).toBe(false);
    });
    scope.stop();
  });
});
