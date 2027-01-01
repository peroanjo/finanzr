<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { api, isWorkspaceContextChangedError } from "../../api/client";
import NavIcon from "../NavIcon.vue";
import { templateIcon } from "../../domain/sections";
import { registerMessages } from "../../i18n";
import { sectionsMessages } from "../../i18n/sectionsMessages";
import { useSessionStore } from "../../stores/session";
import type {
  SectionTemplateItem,
  SectionTemplatesResponse,
  StarterKitItem,
} from "../../types/api";

registerMessages(sectionsMessages);

const emit = defineEmits<{
  applied: [kitKey: string];
  configure: [];
}>();

const { t } = useI18n();
const session = useSessionStore();

const catalog = ref<SectionTemplatesResponse | null>(null);
const loading = ref(false);
const error = ref("");
const applyingKitKey = ref<string | null>(null);
const applyError = ref("");

const isOwner = computed(() => session.isActiveOwner);

const templatesByKey = computed(
  () =>
    new Map<string, SectionTemplateItem>(
      (catalog.value?.templates ?? []).map((item) => [item.key, item]),
    ),
);

const availableKits = computed<
  Array<
    StarterKitItem & {
      sections: Array<{ key: string; name: string; icon: string }>;
    }
  >
>(() =>
  (catalog.value?.starter_kits ?? [])
    .filter((kit) => kit.template_keys.length > 0)
    .map((kit) => ({
      ...kit,
      sections: kit.template_keys.map((key) => {
        const template = templatesByKey.value.get(key);
        return {
          key,
          name: template?.name ?? key,
          icon: templateIcon(key, template?.engine),
        };
      }),
    })),
);

async function loadCatalog() {
  if (!isOwner.value) return;
  loading.value = true;
  error.value = "";
  try {
    catalog.value = await api<SectionTemplatesResponse>("/section-templates");
  } catch (reason) {
    if (isWorkspaceContextChangedError(reason)) return;
    error.value =
      reason instanceof Error && reason.message
        ? reason.message
        : t("sections.onboarding.loadError");
  } finally {
    loading.value = false;
  }
}

async function selectKit(kitKey: string) {
  if (!isOwner.value || applyingKitKey.value) return;
  applyingKitKey.value = kitKey;
  applyError.value = "";
  try {
    await session.applyStarterKit(kitKey);
    emit("applied", kitKey);
  } catch (reason) {
    if (isWorkspaceContextChangedError(reason)) return;
    applyError.value =
      reason instanceof Error && reason.message
        ? reason.message
        : t("sections.onboarding.applyError");
  } finally {
    applyingKitKey.value = null;
  }
}

function openCustomSections() {
  window.dispatchEvent(
    new CustomEvent("finanzr:open-settings", {
      detail: { area: "sections" },
    }),
  );
  emit("configure");
}

onMounted(() => {
  void loadCatalog();
});
</script>

<template>
  <section class="sk-card" aria-labelledby="sk-onboarding-title">
    <template v-if="isOwner">
      <header class="sk-header">
        <p class="sk-eyebrow">{{ t("sections.onboarding.eyebrow") }}</p>
        <h2 id="sk-onboarding-title">{{ t("sections.onboarding.title") }}</h2>
        <p class="sk-description">{{ t("sections.onboarding.description") }}</p>
      </header>

      <div
        v-if="loading"
        class="sk-loading"
        :aria-label="t('sections.onboarding.loading')"
      >
        <div class="sk-skeleton" />
        <div class="sk-skeleton" />
        <div class="sk-skeleton" />
        <div class="sk-skeleton" />
      </div>

      <div v-else-if="error" class="sk-alert" role="alert">
        <p>{{ error }}</p>
        <button type="button" @click="loadCatalog">
          {{ t("common.retry") }}
        </button>
      </div>

      <template v-else>
        <p v-if="applyError" class="sk-alert sk-apply-error" role="alert">
          {{ applyError }}
        </p>

        <div class="sk-grid">
          <article
            v-for="kit in availableKits"
            :key="kit.key"
            class="sk-kit"
            :class="{ 'is-applying': applyingKitKey === kit.key }"
          >
            <div class="sk-kit-head">
              <h3>{{ kit.name }}</h3>
              <span class="sk-kit-count">
                {{
                  t("sections.onboarding.sectionsCount", kit.sections.length)
                }}
              </span>
            </div>
            <p class="sk-kit-description">{{ kit.description }}</p>

            <ul class="sk-pill-list">
              <li
                v-for="section in kit.sections"
                :key="section.key"
                class="sk-pill"
              >
                <NavIcon :name="section.icon" />
                <span>{{ section.name }}</span>
              </li>
            </ul>

            <button
              class="sk-apply-btn"
              type="button"
              :disabled="applyingKitKey !== null"
              @click="selectKit(kit.key)"
            >
              {{
                applyingKitKey === kit.key
                  ? t("sections.onboarding.applying")
                  : t("sections.onboarding.applyKit")
              }}
            </button>
          </article>
        </div>

        <footer class="sk-footer">
          <button
            class="sk-custom-btn"
            type="button"
            :disabled="applyingKitKey !== null"
            @click="openCustomSections"
          >
            {{ t("sections.onboarding.customAction") }}
          </button>
        </footer>
      </template>
    </template>

    <div v-else class="sk-waiting">
      <span class="sk-waiting-mark" aria-hidden="true">
        <NavIcon name="layers" />
      </span>
      <h2 id="sk-onboarding-title">
        {{ t("sections.onboarding.waitingTitle") }}
      </h2>
      <p>{{ t("sections.onboarding.waitingDescription") }}</p>
    </div>
  </section>
</template>

<style scoped>
.sk-card {
  display: flex;
  flex-direction: column;
  gap: 24px;
  padding: 32px;
  border: 1px solid var(--fz-line);
  border-radius: 16px;
  background: var(--fz-surface);
  box-shadow: 0 1px 2px rgba(15, 23, 18, 0.03);
}

.sk-header {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-width: 640px;
}

.sk-eyebrow {
  margin: 0;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--fz-accent);
}

.sk-header h2,
.sk-waiting h2 {
  margin: 0;
  font-size: 22px;
  font-weight: 660;
  letter-spacing: -0.03em;
  color: var(--fz-ink);
}

.sk-description,
.sk-waiting p {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.55;
  color: var(--fz-muted);
}

.sk-loading {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.sk-skeleton {
  height: 176px;
  border-radius: 14px;
  border: 1px solid var(--fz-line);
  background: linear-gradient(
    90deg,
    var(--fz-surface) 0%,
    var(--fz-surface-soft) 50%,
    var(--fz-surface) 100%
  );
  background-size: 200% 100%;
  animation: sk-shimmer 1.6s ease-in-out infinite;
}

@keyframes sk-shimmer {
  0% {
    background-position: 200% 0;
  }
  100% {
    background-position: -200% 0;
  }
}

.sk-alert {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  border: 1px solid color-mix(in srgb, var(--fz-negative) 32%, var(--fz-line));
  border-radius: 12px;
  background: color-mix(in srgb, var(--fz-negative) 8%, var(--fz-surface));
  color: var(--fz-negative);
  font-size: 13px;
  font-weight: 600;
}

.sk-alert p {
  margin: 0;
}

.sk-alert button {
  height: 32px;
  padding: 0 12px;
  border: 1px solid var(--fz-line);
  border-radius: 8px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.sk-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.sk-kit {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 20px;
  border: 1px solid var(--fz-line);
  border-radius: 14px;
  background: color-mix(in srgb, var(--fz-surface-soft) 35%, var(--fz-surface));
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}

.sk-kit:hover {
  border-color: color-mix(in srgb, var(--fz-accent) 45%, var(--fz-line));
  box-shadow: 0 6px 20px rgba(15, 23, 18, 0.05);
}

.sk-kit-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
}

.sk-kit-head h3 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 660;
  letter-spacing: -0.02em;
  color: var(--fz-ink);
}

.sk-kit-count {
  font-size: 11px;
  font-weight: 600;
  color: var(--fz-muted);
  white-space: nowrap;
}

.sk-kit-description {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.45;
  color: var(--fz-muted);
}

.sk-pill-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.sk-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 9px;
  border: 1px solid var(--fz-line);
  border-radius: 999px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  font-size: 11.5px;
  font-weight: 600;
}

.sk-pill :deep(svg) {
  width: 13px;
  height: 13px;
  color: var(--fz-accent);
}

.sk-apply-btn {
  margin-top: auto;
  height: 36px;
  padding: 0 14px;
  border: 0;
  border-radius: 9px;
  background: var(--fz-accent);
  color: #ffffff;
  font-size: 12.5px;
  font-weight: 620;
  cursor: pointer;
  align-self: flex-start;
  transition: background 0.15s ease;
}

.app-shell[data-theme="dark"] .sk-apply-btn {
  color: #0d1511;
}

.sk-apply-btn:hover:not(:disabled) {
  background: color-mix(in srgb, var(--fz-accent) 88%, var(--fz-ink));
}

.sk-apply-btn:disabled {
  opacity: 0.6;
  cursor: wait;
}

.sk-footer {
  display: flex;
  justify-content: flex-start;
  padding-top: 6px;
  border-top: 1px solid var(--fz-line);
}

.sk-custom-btn {
  height: 36px;
  padding: 0 14px;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background 0.15s ease;
}

.sk-custom-btn:hover:not(:disabled) {
  border-color: var(--fz-accent);
  background: var(--fz-surface-soft);
}

.sk-waiting {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 10px;
  padding: 28px 16px;
  max-width: 480px;
  margin: 0 auto;
}

.sk-waiting-mark {
  width: 44px;
  height: 44px;
  display: grid;
  place-items: center;
  border-radius: 12px;
  background: var(--fz-surface-soft);
  color: var(--fz-muted);
}

@media (max-width: 820px) {
  .sk-card {
    padding: 22px 18px;
  }
  .sk-grid,
  .sk-loading {
    grid-template-columns: 1fr;
  }
}
</style>
