<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";

const { t } = useI18n();

const steps = computed(() => [
  {
    number: "01",
    code: "BaseImporter",
    title: t("settings.importerGuide.steps.reference.title"),
    description: t("settings.importerGuide.steps.reference.description"),
  },
  {
    number: "02",
    code: "_parse()",
    title: t("settings.importerGuide.steps.parse.title"),
    description: t("settings.importerGuide.steps.parse.description"),
  },
  {
    number: "03",
    code: "importers.register()",
    title: t("settings.importerGuide.steps.register.title"),
    description: t("settings.importerGuide.steps.register.description"),
  },
  {
    number: "04",
    code: "tests/test_importers.py",
    title: t("settings.importerGuide.steps.test.title"),
    description: t("settings.importerGuide.steps.test.description"),
  },
]);

const targets = computed(() => [
  {
    key: "fund_orders",
    label: t("settings.importerGuide.targets.funds.label"),
    description: t("settings.importerGuide.targets.funds.description"),
  },
  {
    key: "stock_orders",
    label: t("settings.importerGuide.targets.stocks.label"),
    description: t("settings.importerGuide.targets.stocks.description"),
  },
  {
    key: "crypto_orders",
    label: t("settings.importerGuide.targets.crypto.label"),
    description: t("settings.importerGuide.targets.crypto.description"),
  },
]);

const rules = computed(() => [
  t("settings.importerGuide.rules.stateless"),
  t("settings.importerGuide.rules.noDependencies"),
  t("settings.importerGuide.rules.encoding"),
  t("settings.importerGuide.rules.syntheticData"),
]);
</script>

<template>
  <article class="importer-guide">
    <header class="guide-header">
      <div>
        <p>{{ t("settings.importerGuide.eyebrow") }}</p>
        <h3>{{ t("settings.importerGuide.title") }}</h3>
      </div>
      <code>finanzr/importers/</code>
    </header>

    <p class="guide-description">{{ t("settings.importerGuide.intro") }}</p>

    <section class="guide-section">
      <header>
        <h4>{{ t("settings.importerGuide.stepsTitle") }}</h4>
        <span>{{ t("settings.importerGuide.stepsSummary") }}</span>
      </header>
      <ol class="step-list">
        <li v-for="step in steps" :key="step.number" class="step-row">
          <div>
            <b>{{ step.number }}</b>
            <span>
              <strong>{{ step.title }}</strong>
              <code>{{ step.code }}</code>
            </span>
          </div>
          <p>{{ step.description }}</p>
        </li>
      </ol>
    </section>

    <section class="guide-section">
      <header>
        <h4>{{ t("settings.importerGuide.targetsTitle") }}</h4>
        <span>{{ targets.length }}</span>
      </header>
      <div class="target-grid">
        <div v-for="target in targets" :key="target.key">
          <span>{{ target.key }}</span>
          <p>
            <strong>{{ target.label }}</strong>
            <small>{{ target.description }}</small>
          </p>
        </div>
      </div>
    </section>

    <section class="guide-section rules-section">
      <header>
        <h4>{{ t("settings.importerGuide.rulesTitle") }}</h4>
      </header>
      <ul>
        <li v-for="rule in rules" :key="rule">{{ rule }}</li>
      </ul>
    </section>

    <section class="guide-section contribute-section">
      <header>
        <h4>{{ t("settings.importerGuide.contributeTitle") }}</h4>
      </header>
      <p>{{ t("settings.importerGuide.contribute") }}</p>
      <a
        href="https://github.com/peroanjo/finanzr/blob/main/docs/create-importer.md"
        target="_blank"
        rel="noopener noreferrer"
      >
        {{ t("settings.importerGuide.link") }} <span aria-hidden="true">↗</span>
      </a>
    </section>
  </article>
</template>

<style scoped>
.importer-guide {
  padding: 28px var(--gutter) 42px;
  font-size: 13.5px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.guide-header,
.guide-section header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px 16px;
}
p,
h3,
h4 {
  margin: 0;
}
.guide-header p {
  margin-bottom: 4px;
  color: var(--fz-muted);
  font-size: 11.5px;
  font-weight: 650;
}
.guide-section header > span,
code,
small,
b {
  color: var(--fz-muted);
  font-size: 12px;
}
.guide-header h3 {
  font-size: 21px;
  line-height: 1.25;
  letter-spacing: -0.03em;
  font-weight: 680;
}
.guide-description {
  margin-top: 12px;
  max-width: 68ch;
}
.guide-section {
  margin-top: 28px;
}
.guide-section header {
  padding-bottom: 8px;
  border-bottom: 1px solid var(--fz-line);
}
h4 {
  font-size: 15.5px;
  font-weight: 660;
  letter-spacing: -0.02em;
}
.step-list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.step-row {
  display: grid;
  grid-template-columns: minmax(0, 0.9fr) minmax(0, 1.5fr);
  gap: 18px;
  padding: 14px 0;
  border-bottom: 1px solid var(--fz-line);
}
.step-row > div {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.step-row b {
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}
.step-row strong,
.target-grid strong {
  font-weight: 650;
}
.step-row code {
  display: block;
}
.step-row p {
  color: var(--fz-muted);
}
.target-grid > div {
  display: grid;
  grid-template-columns: 112px minmax(0, 1fr);
  align-items: baseline;
  gap: 14px;
  padding-top: 12px;
}
.target-grid > div > span {
  color: var(--selected);
  font:
    600 12px "IBM Plex Mono",
    monospace;
}
.target-grid small {
  display: block;
}
.rules-section ul {
  margin: 12px 0 0;
  padding-left: 18px;
}
.rules-section li + li {
  margin-top: 6px;
}
.rules-section li::marker {
  color: var(--fz-accent);
}
.contribute-section p {
  margin-top: 12px;
  max-width: 68ch;
  color: var(--fz-muted);
}
.contribute-section a {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  margin-top: 14px;
  color: var(--selected);
  font-weight: 650;
  text-underline-offset: 3px;
}
.contribute-section a:focus-visible {
  outline: 2px solid var(--fz-accent);
  outline-offset: 2px;
  border-radius: 3px;
}
@media (max-width: 720px) {
  .importer-guide {
    padding-block: 20px 32px;
  }
  .guide-header h3 {
    font-size: 19px;
  }
  .step-row {
    grid-template-columns: 1fr;
    gap: 6px;
  }
  .target-grid > div {
    grid-template-columns: 1fr;
    gap: 2px;
  }
}
</style>
