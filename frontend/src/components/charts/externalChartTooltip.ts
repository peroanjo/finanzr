import type { Chart, TooltipModel } from "chart.js";
import type {
  ChartTooltipFooter,
  ChartTooltipRow,
  TooltipTone,
} from "./ChartTooltip.vue";

export interface ExternalTooltipPayload {
  title: string;
  headline?: string;
  headlineTone?: TooltipTone;
  accentColor?: string;
  rows: ChartTooltipRow[];
  footer?: ChartTooltipFooter | null;
}

type BuildPayloadFn = (context: {
  chart: Chart;
  tooltip: TooltipModel<"line" | "bar">;
}) => ExternalTooltipPayload | null;

function ensureTooltipNode(parent: HTMLElement): HTMLDivElement {
  let node = parent.querySelector<HTMLDivElement>(":scope > .fz-chart-tip");
  if (!node) {
    node = document.createElement("div");
    node.className = "fz-chart-tip";
    node.setAttribute("aria-hidden", "true");
    node.style.opacity = "0";
    parent.appendChild(node);
  }
  return node;
}

function renderContent(node: HTMLDivElement, payload: ExternalTooltipPayload) {
  node.replaceChildren();

  node.classList.toggle("has-accent", Boolean(payload.accentColor));
  if (payload.accentColor) {
    node.style.setProperty("--fz-tip-accent-color", payload.accentColor);
    const accent = document.createElement("span");
    accent.className = "fz-tip-accent";
    node.appendChild(accent);
  } else {
    node.style.removeProperty("--fz-tip-accent-color");
  }

  const head = document.createElement("div");
  head.className = "fz-tip-head";
  if (payload.rows.length || payload.footer) {
    head.classList.add("has-body");
  }

  const title = document.createElement("span");
  title.className = "fz-tip-title";
  title.textContent = payload.title;
  head.appendChild(title);

  if (payload.headline) {
    const headline = document.createElement("strong");
    headline.className = "fz-tip-headline";
    if (payload.headlineTone === "positive")
      headline.classList.add("is-positive");
    if (payload.headlineTone === "negative")
      headline.classList.add("is-negative");
    headline.textContent = payload.headline;
    head.appendChild(headline);
  }
  node.appendChild(head);

  if (payload.rows.length) {
    const list = document.createElement("ul");
    list.className = "fz-tip-list";

    for (const row of payload.rows) {
      const li = document.createElement("li");
      li.className = "fz-tip-row";
      if (!row.color && !row.dashed) li.classList.add("no-dot");

      if (row.color || row.dashed) {
        const dot = document.createElement("i");
        dot.className = "fz-tip-dot";
        if (row.dashed) {
          dot.classList.add("is-dashed");
          if (row.color) dot.style.borderTopColor = row.color;
        } else if (row.color) {
          dot.style.background = row.color;
        }
        li.appendChild(dot);
      }

      const label = document.createElement("span");
      label.className = "fz-tip-label";
      label.textContent = row.label;
      li.appendChild(label);

      const val = document.createElement("strong");
      val.className = "fz-tip-val";
      if (row.tone === "positive") val.classList.add("is-positive");
      if (row.tone === "negative") val.classList.add("is-negative");
      val.textContent = row.value;
      li.appendChild(val);

      list.appendChild(li);
    }

    node.appendChild(list);
  }

  if (payload.footer) {
    const foot = document.createElement("div");
    foot.className = "fz-tip-foot";

    const label = document.createElement("span");
    label.className = "fz-tip-label";
    label.textContent = payload.footer.label;
    foot.appendChild(label);

    const val = document.createElement("strong");
    val.className = "fz-tip-val";
    if (payload.footer.tone === "positive") val.classList.add("is-positive");
    if (payload.footer.tone === "negative") val.classList.add("is-negative");
    val.textContent = payload.footer.value;
    foot.appendChild(val);

    node.appendChild(foot);
  }
}

export function createExternalTooltipHandler(buildPayload: BuildPayloadFn) {
  return (context: { chart: Chart; tooltip: TooltipModel<"line" | "bar"> }) => {
    const { chart, tooltip } = context;
    const parent = chart.canvas.parentElement;
    if (!parent) return;

    const node = ensureTooltipNode(parent);
    if (tooltip.opacity === 0) {
      node.style.opacity = "0";
      return;
    }

    const payload = buildPayload(context);
    if (!payload) {
      node.style.opacity = "0";
      return;
    }

    renderContent(node, payload);

    const width = chart.width || parent.clientWidth || 1;
    const caretX = tooltip.caretX ?? width / 2;
    const leftPct = Math.min(Math.max((caretX / width) * 100, 4), 96);
    const alignRight = leftPct > 58;

    node.classList.toggle("is-right", alignRight);
    node.style.left = `${leftPct}%`;
    node.style.top = `${Math.max(8, Math.min(tooltip.caretY - 20, Math.max(8, (chart.height || 240) - 110)))}px`;
    node.style.opacity = "1";
  };
}

export function clearExternalTooltip(canvas?: HTMLCanvasElement | null) {
  const node = canvas?.parentElement?.querySelector(":scope > .fz-chart-tip");
  node?.remove();
}
