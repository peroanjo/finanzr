<script setup lang="ts">
import { computed, defineAsyncComponent } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";
import { registerMessages } from "../i18n";
import { sectionsMessages } from "../i18n/sectionsMessages";
import { useSessionStore } from "../stores/session";

registerMessages(sectionsMessages);

const BalanceAccountsSection = defineAsyncComponent(
  async () => (await import("./BalanceAccountsSection.vue")).default,
);
const TradedPortfolioSection = defineAsyncComponent(
  async () => (await import("./TradedPortfolioSection.vue")).default,
);
const CashflowProjectsSection = defineAsyncComponent(
  async () => (await import("./CashflowProjectsSection.vue")).default,
);

const route = useRoute();
const session = useSessionStore();
const { t } = useI18n();

const slug = computed(() => String(route.params.slug ?? ""));

const currentSection = computed(
  () =>
    session.activeSections.find((section) => section.slug === slug.value) ??
    null,
);
</script>

<template>
  <BalanceAccountsSection
    v-if="currentSection?.engine === 'balance_accounts'"
    :key="currentSection.engine"
    :section="currentSection"
  />
  <TradedPortfolioSection
    v-else-if="currentSection?.engine === 'traded_portfolio'"
    :key="currentSection.engine"
    :section="currentSection"
  />
  <CashflowProjectsSection
    v-else-if="currentSection?.engine === 'cashflow_projects'"
    :key="currentSection.engine"
    :section="currentSection"
  />
  <section v-else class="sr-shell" aria-live="polite">
    <article class="sr-not-found">
      <span class="sr-not-found-mark" aria-hidden="true">?</span>
      <div class="sr-not-found-copy">
        <h2>{{ t("sections.notFound.title") }}</h2>
        <p>{{ t("sections.notFound.description") }}</p>
      </div>
      <RouterLink to="/" class="sr-back-link">
        {{ t("sections.notFound.backToOverview") }}
      </RouterLink>
    </article>
  </section>
</template>

<style scoped>
.sr-shell {
  width: min(100%, 1440px);
  margin: 0 auto;
  padding: 12px 48px 56px;
}

.sr-not-found {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 14px;
  padding: 48px 28px;
  border: 1px solid var(--fz-line);
  border-radius: 16px;
  background: var(--fz-surface);
}

.sr-not-found-mark {
  width: 44px;
  height: 44px;
  display: grid;
  place-items: center;
  border-radius: 12px;
  background: var(--fz-surface-soft);
  color: var(--fz-muted);
  font-size: 18px;
  font-weight: 700;
}

.sr-not-found-copy h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 650;
  letter-spacing: -0.025em;
  color: var(--fz-ink);
}

.sr-not-found-copy p {
  margin: 6px 0 0;
  max-width: 440px;
  font-size: 13.5px;
  line-height: 1.5;
  color: var(--fz-muted);
}

.sr-back-link {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 38px;
  padding: 0 16px;
  border-radius: 9px;
  background: var(--fz-accent);
  color: #ffffff;
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  transition: background 0.15s ease;
}

.app-shell[data-theme="dark"] .sr-back-link {
  color: #0d1511;
}

.sr-back-link:hover {
  background: color-mix(in srgb, var(--fz-accent) 88%, var(--fz-ink));
}

@media (max-width: 1200px) {
  .sr-shell {
    padding-inline: 24px;
  }
}

@media (max-width: 720px) {
  .sr-shell {
    padding: 8px 16px 36px;
  }
}
</style>
