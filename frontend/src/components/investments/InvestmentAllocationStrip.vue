<script setup lang="ts">
export interface InvestmentAllocationItem {
  key: string;
  label: string;
  value: number;
  share: number;
  color: string;
}

defineProps<{
  items: InvestmentAllocationItem[];
  total: number;
  accountLabel: string;
  title: string;
  barLabel: string;
  emptyLabel: string;
  formatValue: (value: number) => string;
  formatShare: (value: number) => string;
  segmentAria: (item: InvestmentAllocationItem) => string;
  hoveredKey?: string | null;
}>();

const emit = defineEmits<{
  hover: [key: string | null];
}>();
</script>

<template>
  <div
    class="fund-position-allocation investment-allocation-strip"
    data-testid="fund-position-allocation"
    role="group"
    :aria-label="`${title} · ${accountLabel}`"
  >
    <div class="fund-position-allocation-header">
      <div class="alloc-title-group">
        <strong>{{ title }}</strong>
        <span class="alloc-sep" aria-hidden="true">·</span>
        <span>{{ accountLabel }}</span>
      </div>
      <div class="alloc-right-group">
        <slot name="controls" />
        <strong v-if="items.length" class="fund-position-allocation-total">{{
          formatValue(total)
        }}</strong>
      </div>
    </div>

    <template v-if="items.length">
      <div
        class="fund-position-allocation-bar"
        role="group"
        :aria-label="barLabel"
      >
        <span
          v-for="item in items"
          :key="item.key"
          class="fund-position-allocation-segment"
          :class="{
            'is-dimmed': hoveredKey && hoveredKey !== item.key,
          }"
          :style="{ width: `${item.share * 100}%`, background: item.color }"
          role="img"
          tabindex="0"
          :aria-label="segmentAria(item)"
          @mouseenter="emit('hover', item.key)"
          @mouseleave="emit('hover', null)"
          @focus="emit('hover', item.key)"
          @blur="emit('hover', null)"
        >
          <span
            class="fund-position-allocation-tooltip"
            :style="{ '--alloc-accent': item.color }"
            role="tooltip"
          >
            <i class="alloc-tip-accent" aria-hidden="true" />
            <strong>{{ item.label }}</strong>
            <span
              >{{ formatValue(item.value) }} ·
              {{ formatShare(item.share) }}</span
            >
          </span>
        </span>
      </div>

      <ul class="alloc-legend">
        <li
          v-for="item in items"
          :key="item.key"
          :class="{ 'is-dimmed': hoveredKey && hoveredKey !== item.key }"
          @mouseenter="emit('hover', item.key)"
          @mouseleave="emit('hover', null)"
        >
          <i :style="{ background: item.color }" aria-hidden="true" />
          <span class="alloc-legend-name">{{ item.label }}</span>
          <span class="alloc-legend-share">{{ formatShare(item.share) }}</span>
        </li>
      </ul>
    </template>
    <p v-else class="fund-position-allocation-empty">{{ emptyLabel }}</p>
  </div>
</template>

<style scoped>
.investment-allocation-strip {
  margin-bottom: 18px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--fz-line);
}

.fund-position-allocation-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.alloc-title-group {
  display: flex;
  align-items: baseline;
  gap: 6px;
  min-width: 0;
}

.alloc-title-group strong {
  font-size: 12px;
  font-weight: 650;
  color: var(--fz-ink);
}

.alloc-title-group span {
  font-size: 11.5px;
  color: var(--fz-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.alloc-right-group {
  display: inline-flex;
  align-items: center;
  gap: 12px;
}

.fund-position-allocation-total {
  flex: 0 0 auto;
  font-size: 12px;
  font-weight: 650;
  color: var(--fz-ink);
  font-variant-numeric: tabular-nums;
}

.fund-position-allocation-bar {
  height: 8px;
  display: flex;
  gap: 2px;
  margin-top: 10px;
  overflow: visible;
  border-radius: 999px;
}

.fund-position-allocation-segment {
  position: relative;
  height: 100%;
  display: block;
  flex: 0 0 auto;
  border-radius: 3px;
  cursor: default;
  transition: opacity 0.14s ease;
}

.fund-position-allocation-segment.is-dimmed {
  opacity: 0.35;
}

.fund-position-allocation-segment:first-child {
  border-radius: 999px 3px 3px 999px;
}

.fund-position-allocation-segment:last-child {
  border-radius: 3px 999px 999px 3px;
}

.fund-position-allocation-segment:only-child {
  border-radius: 999px;
}

.fund-position-allocation-segment:focus-visible {
  outline: 2px solid var(--fz-ink);
  outline-offset: 2px;
}

.fund-position-allocation-tooltip {
  position: absolute;
  top: calc(100% + 8px);
  left: 50%;
  width: max-content;
  max-width: min(260px, calc(100vw - 32px));
  display: grid;
  gap: 3px;
  padding: 9px 12px 9px 15px;
  border: 1px solid var(--fz-tip-border);
  border-radius: 11px;
  color: var(--fz-tip-ink);
  background: var(--fz-tip-bg);
  box-shadow: var(--fz-tip-shadow);
  backdrop-filter: blur(12px) saturate(130%);
  font-size: 11.5px;
  font-variant-numeric: tabular-nums;
  line-height: 1.3;
  text-align: left;
  white-space: nowrap;
  pointer-events: none;
  opacity: 0;
  visibility: hidden;
  transform: translate(-50%, -3px);
  transition:
    opacity 0.12s ease,
    transform 0.12s ease,
    visibility 0.12s ease;
  z-index: 30;
}

.alloc-tip-accent {
  position: absolute;
  top: 8px;
  bottom: 8px;
  left: 0;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--alloc-accent, var(--fz-accent));
}

.fund-position-allocation-tooltip strong {
  overflow: hidden;
  max-width: 224px;
  font-size: 11.5px;
  font-weight: 650;
  color: var(--fz-tip-ink);
  text-overflow: ellipsis;
}

.fund-position-allocation-tooltip > span {
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 11px;
  font-weight: 600;
  color: var(--fz-tip-muted);
}

.fund-position-allocation-segment:hover .fund-position-allocation-tooltip,
.fund-position-allocation-segment:focus-visible
  .fund-position-allocation-tooltip {
  opacity: 1;
  visibility: visible;
  transform: translate(-50%, 0);
}

.fund-position-allocation-segment:first-child
  .fund-position-allocation-tooltip {
  left: 0;
  transform: translate(0, -3px);
}

.fund-position-allocation-segment:first-child:hover
  .fund-position-allocation-tooltip,
.fund-position-allocation-segment:first-child:focus-visible
  .fund-position-allocation-tooltip {
  transform: translate(0, 0);
}

.fund-position-allocation-segment:last-child .fund-position-allocation-tooltip {
  right: 0;
  left: auto;
  transform: translate(0, -3px);
}

.fund-position-allocation-segment:last-child:hover
  .fund-position-allocation-tooltip,
.fund-position-allocation-segment:last-child:focus-visible
  .fund-position-allocation-tooltip {
  transform: translate(0, 0);
}

.alloc-legend {
  list-style: none;
  margin: 10px 0 0;
  padding: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
}

.alloc-legend li {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  color: var(--fz-muted);
  cursor: default;
  transition: opacity 0.14s ease;
}

.alloc-legend li.is-dimmed {
  opacity: 0.4;
}

.alloc-legend i {
  width: 8px;
  height: 8px;
  border-radius: 2.5px;
  flex: 0 0 auto;
}

.alloc-legend-name {
  color: var(--fz-ink);
  font-weight: 560;
  max-width: 170px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.alloc-legend-share {
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 11px;
  color: var(--fz-muted);
}

.fund-position-allocation-empty {
  margin: 10px 0 0;
  color: var(--fz-muted);
  font-size: 12px;
}

@media (prefers-reduced-motion: reduce) {
  .fund-position-allocation-tooltip,
  .fund-position-allocation-segment,
  .alloc-legend li {
    transition: none;
  }
}
</style>
