<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { useI18n } from "vue-i18n";
import { useSessionStore } from "../stores/session";
import { buildLabel } from "../buildInfo";
import { useFintechBackdrop } from "../composables/useFintechBackdrop";
import {
  WORKSPACE_CURRENCIES,
  currencyDisplayName,
  currencyOptionLabel,
} from "../domain/currencies";
import { registerMessages, useLocalePreference } from "../i18n";
import { setupMessages } from "../i18n/setupMessages";

registerMessages(setupMessages);

type Theme = "light" | "dark";

const displayName = ref("");
const email = ref("");
const baseCurrency = ref("EUR");
const password = ref("");
const passwordConfirmation = ref("");
const error = ref("");
const submitting = ref(false);
const passwordVisible = ref(false);
const confirmVisible = ref(false);

const theme = ref<Theme>("light");
const backdropCanvas = ref<HTMLCanvasElement | null>(null);
const sheenX = ref("50%");
const sheenY = ref("0%");

const logoUrl = `${import.meta.env.BASE_URL}finanzr-logo.svg`;
const session = useSessionStore();
const router = useRouter();
const { t } = useI18n();
const {
  locale,
  supportedLocales,
  selectLoginLocale,
  clearLoginLocaleChoice,
  loadInstallationLocale,
} = useLocalePreference();

useFintechBackdrop(backdropCanvas, theme);

const currencyOptions = computed(() =>
  WORKSPACE_CURRENCIES.map((code) => ({
    code,
    label: currencyOptionLabel(code, locale.value),
  })),
);

const workspacePreviewName = computed(
  () => displayName.value.trim() || t("setup.previewFallbackName"),
);

const workspaceInitials = computed(() => {
  const source = displayName.value.trim() || email.value.trim();
  if (!source) return "F";
  return source
    .split(/[\s@._-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");
});

const selectedCurrencyName = computed(() =>
  currencyDisplayName(baseCurrency.value, locale.value),
);

const accountStepDone = computed(
  () =>
    displayName.value.trim().length > 0 &&
    /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.value.trim()),
);

const passwordLongEnough = computed(() => password.value.length >= 12);
const passwordStepDone = computed(
  () =>
    passwordLongEnough.value && password.value === passwordConfirmation.value,
);

function handleCardPointerMove(event: MouseEvent) {
  const target = event.currentTarget as HTMLElement | null;
  if (!target) return;
  const rect = target.getBoundingClientRect();
  sheenX.value = `${(((event.clientX - rect.left) / rect.width) * 100).toFixed(1)}%`;
  sheenY.value = `${(((event.clientY - rect.top) / rect.height) * 100).toFixed(1)}%`;
}

function toggleTheme() {
  theme.value = theme.value === "light" ? "dark" : "light";
  globalThis.localStorage?.setItem("finanzr-theme", theme.value);
}

onMounted(() => {
  void loadInstallationLocale();
  const savedTheme = globalThis.localStorage?.getItem("finanzr-theme");
  if (savedTheme === "dark" || savedTheme === "light") {
    theme.value = savedTheme;
  }
});

async function submit() {
  if (submitting.value) return;
  error.value = "";

  const trimmedName = displayName.value.trim();
  if (!trimmedName) {
    error.value = t("setup.nameRequired");
    return;
  }
  if (password.value.length < 12) {
    error.value = t("setup.passwordTooShort");
    return;
  }
  if (password.value !== passwordConfirmation.value) {
    error.value = t("setup.passwordMismatch");
    return;
  }

  submitting.value = true;
  try {
    await session.completeSetup({
      display_name: trimmedName,
      email: email.value,
      base_currency: baseCurrency.value,
      password: password.value,
      password_confirmation: passwordConfirmation.value,
      language: locale.value,
    });
    clearLoginLocaleChoice();
    await router.push("/");
  } catch (reason) {
    error.value =
      reason instanceof Error ? reason.message : t("setup.genericError");
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <main class="fz-login" :data-theme="theme">
    <div class="fz-login-backdrop" aria-hidden="true">
      <span class="fz-aura fz-aura-primary" />
      <span class="fz-aura fz-aura-secondary" />
      <canvas ref="backdropCanvas" class="fz-backdrop-canvas" />
    </div>

    <header class="fz-login-header">
      <a class="fz-brand" href="/app/setup" aria-label="Finanzr">
        <img :src="logoUrl" alt="" width="30" height="30" />
        <span
          >finanzr<span class="fz-brand-dot" aria-hidden="true">.</span></span
        >
      </a>

      <div class="fz-header-controls">
        <label class="login-language-picker">
          <span>{{ t("setup.selectLanguage") }}</span>
          <svg viewBox="0 0 20 20" aria-hidden="true">
            <circle cx="10" cy="10" r="7.5" />
            <path
              d="M2.8 10h14.4M10 2.5a11 11 0 0 1 0 15M10 2.5a11 11 0 0 0 0 15"
            />
          </svg>
          <select
            :value="locale"
            :aria-label="t('setup.selectLanguage')"
            @change="
              selectLoginLocale(
                ($event.target as HTMLSelectElement).value as 'es-ES' | 'en',
              )
            "
          >
            <option
              v-for="item in supportedLocales"
              :key="item.code"
              :value="item.code"
            >
              {{ item.label }}
            </option>
          </select>
        </label>

        <button
          class="fz-theme-toggle"
          type="button"
          :aria-label="
            theme === 'light'
              ? t('setup.switchToDark')
              : t('setup.switchToLight')
          "
          @click="toggleTheme"
        >
          <svg v-if="theme === 'light'" viewBox="0 0 20 20" aria-hidden="true">
            <path d="M16.2 12.6A6.8 6.8 0 0 1 7.4 3.8a6.8 6.8 0 1 0 8.8 8.8Z" />
          </svg>
          <svg v-else viewBox="0 0 20 20" aria-hidden="true">
            <circle cx="10" cy="10" r="3.5" />
            <path
              d="M10 2.5v2M10 15.5v2M2.5 10h2M15.5 10h2M4.7 4.7l1.4 1.4M13.9 13.9l1.4 1.4M15.3 4.7l-1.4 1.4M6.1 13.9l-1.4 1.4"
            />
          </svg>
        </button>
      </div>
    </header>

    <section class="fz-login-main">
      <div class="fz-stage">
        <div class="fz-stage-copy">
          <p class="fz-eyebrow">
            <span class="fz-eyebrow-dot" aria-hidden="true" />
            {{ t("setup.eyebrow") }}
          </p>
          <h1>{{ t("setup.headline") }}</h1>
          <p>{{ t("setup.subhead") }}</p>
        </div>

        <article
          class="fz-instrument-card"
          :aria-label="t('setup.previewAria')"
          :style="{ '--mx': sheenX, '--my': sheenY }"
          @mousemove="handleCardPointerMove"
        >
          <div class="fz-setup-header">
            <div class="fz-setup-identity">
              <span class="fz-setup-avatar" aria-hidden="true">{{
                workspaceInitials
              }}</span>
              <div class="fz-setup-identity-copy">
                <strong>{{ workspacePreviewName }}</strong>
                <span>{{ t("setup.roleBadge") }}</span>
              </div>
            </div>
            <span class="fz-currency-badge">{{ baseCurrency }}</span>
          </div>

          <ol class="fz-setup-checklist">
            <li class="fz-setup-step" :class="{ done: accountStepDone }">
              <span class="fz-setup-step-mark" aria-hidden="true">
                <svg v-if="accountStepDone" viewBox="0 0 16 16">
                  <path d="M3.5 8.5 6.5 11.5 12.5 4.8" />
                </svg>
                <template v-else>1</template>
              </span>
              <div class="fz-setup-step-copy">
                <strong>{{ t("setup.stepAccount") }}</strong>
                <span>{{ email.trim() || t("setup.stepAccountPending") }}</span>
              </div>
              <span class="fz-setup-step-meta">admin</span>
            </li>

            <li class="fz-setup-step done">
              <span class="fz-setup-step-mark" aria-hidden="true">
                <svg viewBox="0 0 16 16">
                  <path d="M3.5 8.5 6.5 11.5 12.5 4.8" />
                </svg>
              </span>
              <div class="fz-setup-step-copy">
                <strong>{{ t("setup.stepCurrency") }}</strong>
                <span>{{ selectedCurrencyName }}</span>
              </div>
              <span class="fz-setup-step-meta">{{ baseCurrency }}</span>
            </li>

            <li class="fz-setup-step" :class="{ done: passwordStepDone }">
              <span class="fz-setup-step-mark" aria-hidden="true">
                <svg v-if="passwordStepDone" viewBox="0 0 16 16">
                  <path d="M3.5 8.5 6.5 11.5 12.5 4.8" />
                </svg>
                <template v-else>3</template>
              </span>
              <div class="fz-setup-step-copy">
                <strong>{{ t("setup.stepSecurity") }}</strong>
                <span>{{
                  passwordStepDone
                    ? t("setup.stepSecurityReady")
                    : t("setup.stepSecurityPending")
                }}</span>
              </div>
              <span class="fz-setup-step-meta">{{
                t("setup.passwordCounter", {
                  count: Math.min(password.length, 12),
                })
              }}</span>
            </li>
          </ol>

          <div class="fz-setup-next">
            <span class="fz-setup-next-label">{{
              t("setup.nextStepLabel")
            }}</span>
            <span class="fz-setup-next-copy">{{
              t("setup.nextStepCopy")
            }}</span>
          </div>
        </article>
      </div>

      <aside class="login-panel">
        <form @submit.prevent="submit">
          <header>
            <h2>{{ t("setup.heading") }}</h2>
          </header>

          <div class="form-fields form-fields--setup">
            <label>
              <span>{{ t("setup.name") }}</span>
              <div class="input-shell">
                <svg viewBox="0 0 20 20" aria-hidden="true">
                  <circle cx="10" cy="6.5" r="3" />
                  <path d="M4.5 16.5c0-3 2.5-5 5.5-5s5.5 2 5.5 5" />
                </svg>
                <input
                  v-model.trim="displayName"
                  name="display_name"
                  autocomplete="name"
                  type="text"
                  maxlength="120"
                  :placeholder="t('setup.namePlaceholder')"
                  required
                />
              </div>
            </label>

            <label>
              <span>{{ t("setup.email") }}</span>
              <div class="input-shell">
                <svg viewBox="0 0 20 20" aria-hidden="true">
                  <rect x="2.75" y="4.5" width="14.5" height="11" rx="2" />
                  <path d="m3.5 6 6.5 4.5L16.5 6" />
                </svg>
                <input
                  v-model.trim="email"
                  name="email"
                  autocomplete="email"
                  inputmode="email"
                  type="email"
                  :placeholder="t('setup.emailPlaceholder')"
                  required
                />
              </div>
            </label>

            <label>
              <span>{{ t("setup.baseCurrency") }}</span>
              <div class="input-shell">
                <svg viewBox="0 0 20 20" aria-hidden="true">
                  <circle cx="10" cy="10" r="6.5" />
                  <path
                    d="M10 6v8M7.8 8.5c0-1 1-1.5 2.2-1.5s2.2.5 2.2 1.5-1 1.3-2.2 1.5-2.2.5-2.2 1.5 1 1.5 2.2 1.5 2.2-.5 2.2-1.5"
                  />
                </svg>
                <select
                  v-model="baseCurrency"
                  name="base_currency"
                  :aria-label="t('setup.baseCurrency')"
                >
                  <option
                    v-for="item in currencyOptions"
                    :key="item.code"
                    :value="item.code"
                  >
                    {{ item.label }}
                  </option>
                </select>
              </div>
              <small class="field-hint">{{
                t("setup.baseCurrencyHint")
              }}</small>
            </label>

            <label>
              <div class="form-label-row">
                <span>{{ t("setup.password") }}</span>
                <span
                  class="fz-password-counter"
                  :class="{ ready: passwordLongEnough }"
                  >{{
                    t("setup.passwordCounter", { count: password.length })
                  }}</span
                >
              </div>
              <div class="input-shell">
                <svg viewBox="0 0 20 20" aria-hidden="true">
                  <rect x="4" y="8.5" width="12" height="8" rx="2" />
                  <path d="M7 8.5V6.3a3 3 0 0 1 6 0v2.2" />
                </svg>
                <input
                  v-model="password"
                  name="password"
                  autocomplete="new-password"
                  :type="passwordVisible ? 'text' : 'password'"
                  minlength="12"
                  :placeholder="t('setup.passwordPlaceholder')"
                  required
                />
                <button
                  class="password-toggle"
                  type="button"
                  :aria-label="
                    passwordVisible
                      ? t('setup.hidePassword')
                      : t('setup.showPassword')
                  "
                  @click="passwordVisible = !passwordVisible"
                >
                  <svg
                    v-if="!passwordVisible"
                    viewBox="0 0 20 20"
                    aria-hidden="true"
                  >
                    <path
                      d="M2.5 10s2.8-4.5 7.5-4.5S17.5 10 17.5 10s-2.8 4.5-7.5 4.5S2.5 10 2.5 10Z"
                    />
                    <circle cx="10" cy="10" r="2.2" />
                  </svg>
                  <svg v-else viewBox="0 0 20 20" aria-hidden="true">
                    <path
                      d="M3 3l14 14M8.5 8.6a2.2 2.2 0 0 0 2.9 2.9M6.2 6.3C4 7.6 2.5 10 2.5 10s2.8 4.5 7.5 4.5c1.5 0 2.8-.4 3.9-1.1M10 5.5c4.7 0 7.5 4.5 7.5 4.5a12 12 0 0 1-1.9 2.3"
                    />
                  </svg>
                </button>
              </div>
            </label>

            <label>
              <span>{{ t("setup.passwordConfirmation") }}</span>
              <div class="input-shell">
                <svg viewBox="0 0 20 20" aria-hidden="true">
                  <rect x="4" y="8.5" width="12" height="8" rx="2" />
                  <path d="M7 8.5V6.3a3 3 0 0 1 6 0v2.2" />
                </svg>
                <input
                  v-model="passwordConfirmation"
                  name="password_confirmation"
                  autocomplete="new-password"
                  :type="confirmVisible ? 'text' : 'password'"
                  minlength="12"
                  :placeholder="t('setup.passwordConfirmationPlaceholder')"
                  required
                />
                <button
                  class="password-toggle"
                  type="button"
                  :aria-label="
                    confirmVisible
                      ? t('setup.hidePassword')
                      : t('setup.showPassword')
                  "
                  @click="confirmVisible = !confirmVisible"
                >
                  <svg
                    v-if="!confirmVisible"
                    viewBox="0 0 20 20"
                    aria-hidden="true"
                  >
                    <path
                      d="M2.5 10s2.8-4.5 7.5-4.5S17.5 10 17.5 10s-2.8 4.5-7.5 4.5S2.5 10 2.5 10Z"
                    />
                    <circle cx="10" cy="10" r="2.2" />
                  </svg>
                  <svg v-else viewBox="0 0 20 20" aria-hidden="true">
                    <path
                      d="M3 3l14 14M8.5 8.6a2.2 2.2 0 0 0 2.9 2.9M6.2 6.3C4 7.6 2.5 10 2.5 10s2.8 4.5 7.5 4.5c1.5 0 2.8-.4 3.9-1.1M10 5.5c4.7 0 7.5 4.5 7.5 4.5a12 12 0 0 1-1.9 2.3"
                    />
                  </svg>
                </button>
              </div>
            </label>
          </div>

          <Transition name="login-alert">
            <div v-if="error" class="login-error" role="alert">
              <svg viewBox="0 0 20 20" aria-hidden="true">
                <circle cx="10" cy="10" r="7.5" />
                <path d="M10 6.5v4.2M10 13.5h.01" />
              </svg>
              <p>{{ error }}</p>
            </div>
          </Transition>

          <button class="login-submit" type="submit" :disabled="submitting">
            <svg
              v-if="submitting"
              class="login-spinner"
              viewBox="0 0 20 20"
              aria-hidden="true"
            >
              <path d="M10 3a7 7 0 1 1-7 7" />
            </svg>
            <span>{{
              submitting ? t("setup.submitting") : t("setup.submit")
            }}</span>
            <svg
              v-if="!submitting"
              class="login-submit-arrow"
              viewBox="0 0 20 20"
              aria-hidden="true"
            >
              <path d="M4.5 10h11M11 5.5 15.5 10 11 14.5" />
            </svg>
          </button>
        </form>
      </aside>
    </section>

    <footer class="fz-login-footer">
      <span>{{ t("setup.footer") }}</span>
      <span class="fz-login-version">{{
        t("setup.version", { version: buildLabel })
      }}</span>
    </footer>
  </main>
</template>

<style scoped src="./loginView.css"></style>
