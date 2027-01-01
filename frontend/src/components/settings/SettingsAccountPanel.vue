<script setup lang="ts">
import { ref, watch } from "vue";
import { useI18n } from "vue-i18n";

const props = defineProps<{
  initialDisplayName: string;
  initialEmail: string;
  roleLabel: string;
  identityBusy: boolean;
  identityError: string;
  identitySuccess: string;
  passwordBusy: boolean;
  passwordError: string;
  passwordSuccess: string;
}>();

const emit = defineEmits<{
  saveIdentity: [
    payload: { displayName: string; email: string; password: string },
  ];
  savePassword: [
    payload: {
      currentPassword: string;
      newPassword: string;
      confirmation: string;
    },
  ];
}>();

const { t } = useI18n();
const accountDisplayName = ref(props.initialDisplayName);
const accountEmail = ref(props.initialEmail);
const identityPassword = ref("");
const currentPassword = ref("");
const newPassword = ref("");
const passwordConfirmation = ref("");

watch(
  () => props.initialDisplayName,
  (value) => {
    accountDisplayName.value = value;
  },
);
watch(
  () => props.initialEmail,
  (value) => {
    accountEmail.value = value;
  },
);
watch(
  () => props.identitySuccess,
  (success) => {
    if (success) identityPassword.value = "";
  },
);
watch(
  () => props.passwordSuccess,
  (success) => {
    if (success) {
      currentPassword.value = "";
      newPassword.value = "";
      passwordConfirmation.value = "";
    }
  },
);

function saveIdentity() {
  emit("saveIdentity", {
    displayName: accountDisplayName.value,
    email: accountEmail.value,
    password: identityPassword.value,
  });
}

function savePassword() {
  emit("savePassword", {
    currentPassword: currentPassword.value,
    newPassword: newPassword.value,
    confirmation: passwordConfirmation.value,
  });
}
</script>

<template>
  <article class="account-document">
    <header class="account-document-header">
      <div>
        <p>{{ t("settings.identityAndAccess") }}</p>
        <h3>{{ t("settings.yourAccount") }}</h3>
      </div>
      <span>{{ props.roleLabel }}</span>
    </header>
    <p class="account-intro">{{ t("settings.accountIntro") }}</p>

    <div class="account-form-grid">
      <form class="account-form-card" @submit.prevent="saveIdentity">
        <header>
          <div>
            <p>{{ t("settings.identification") }}</p>
            <h4>{{ t("settings.profileAndEmail") }}</h4>
          </div>
        </header>
        <p>{{ t("settings.identityHelp") }}</p>
        <label>
          <span>{{ t("settings.displayName") }}</span>
          <input
            v-model.trim="accountDisplayName"
            type="text"
            autocomplete="name"
            maxlength="120"
          />
        </label>
        <label>
          <span>{{ t("settings.email") }}</span>
          <input
            v-model.trim="accountEmail"
            type="email"
            autocomplete="email"
            required
          />
        </label>
        <label>
          <span>{{ t("settings.currentPassword") }}</span>
          <input
            v-model="identityPassword"
            type="password"
            autocomplete="current-password"
            required
          />
        </label>
        <p
          v-if="props.identityError"
          class="account-form-message error"
          role="alert"
        >
          {{ props.identityError }}
        </p>
        <p
          v-else-if="props.identitySuccess"
          class="account-form-message success"
          role="status"
        >
          {{ props.identitySuccess }}
        </p>
        <button type="submit" :disabled="props.identityBusy">
          {{
            props.identityBusy ? t("common.saving") : t("settings.saveProfile")
          }}
        </button>
      </form>

      <form class="account-form-card" @submit.prevent="savePassword">
        <header>
          <div>
            <p>{{ t("settings.security") }}</p>
            <h4>{{ t("settings.password") }}</h4>
          </div>
        </header>
        <p>{{ t("settings.passwordHelp") }}</p>
        <label>
          <span>{{ t("settings.currentPassword") }}</span>
          <input
            v-model="currentPassword"
            type="password"
            autocomplete="current-password"
            required
          />
        </label>
        <label>
          <span>{{ t("settings.newPassword") }}</span>
          <input
            v-model="newPassword"
            type="password"
            autocomplete="new-password"
            minlength="12"
            required
          />
        </label>
        <label>
          <span>{{ t("settings.repeatNewPassword") }}</span>
          <input
            v-model="passwordConfirmation"
            type="password"
            autocomplete="new-password"
            minlength="12"
            required
          />
        </label>
        <p
          v-if="props.passwordError"
          class="account-form-message error"
          role="alert"
        >
          {{ props.passwordError }}
        </p>
        <p
          v-else-if="props.passwordSuccess"
          class="account-form-message success"
          role="status"
        >
          {{ props.passwordSuccess }}
        </p>
        <button type="submit" :disabled="props.passwordBusy">
          {{
            props.passwordBusy
              ? t("settings.updating")
              : t("settings.changePassword")
          }}
        </button>
      </form>
    </div>
  </article>
</template>

<style scoped>
.account-document {
  padding: 28px var(--gutter) 42px;
  font-size: 13.5px;
  line-height: 1.55;
}
.account-document-header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 18px;
}
.account-document-header p {
  margin: 0 0 4px;
  color: var(--fz-muted);
  font-size: 11.5px;
  font-weight: 650;
}
.account-document-header h3 {
  margin: 0;
  font-size: 21px;
  font-weight: 680;
  line-height: 1.25;
  letter-spacing: -0.03em;
}
.account-document-header > span {
  font-size: 13px;
  font-weight: 620;
  color: var(--selected);
}
.account-intro {
  max-width: 62ch;
  margin: 8px 0 0;
  color: var(--fz-muted);
  font-size: 13.5px;
  line-height: 1.55;
}
.account-form-grid {
  margin-top: 26px;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 32px;
  align-items: start;
}
.account-form-card {
  min-width: 0;
  display: grid;
  gap: 13px;
}
.account-form-card > header {
  display: flex;
  align-items: center;
  gap: 10px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--fz-line);
}
.account-form-card > header div {
  display: grid;
  gap: 2px;
}
.account-form-card > header p {
  margin: 0;
  color: var(--fz-muted);
  font-size: 11.5px;
  font-weight: 650;
}
.account-form-card h4 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 660;
  letter-spacing: -0.02em;
}
.account-form-card > p {
  min-height: 36px;
  margin: 0;
  color: var(--fz-muted);
  font-size: 12.5px;
  line-height: 1.5;
}
.account-form-card label {
  display: grid;
  gap: 6px;
}
.account-form-card label > span {
  color: var(--fz-muted);
  font-size: 12.5px;
  font-weight: 620;
}
.account-form-card input {
  width: 100%;
  height: 40px;
  padding: 0 12px;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  outline: 0;
  background: var(--fz-surface);
  color: var(--fz-ink);
  font: inherit;
  font-size: 13.5px;
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}
.account-form-card input:focus {
  border-color: color-mix(in srgb, var(--fz-accent) 58%, var(--fz-line));
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--fz-accent) 10%, transparent);
}
.account-form-card > button {
  justify-self: start;
  min-height: 38px;
  min-width: 130px;
  margin-top: 2px;
  padding: 0 16px;
  border: 0;
  border-radius: 9px;
  background: var(--fz-accent);
  color: var(--fz-surface);
  font: inherit;
  font-size: 13px;
  font-weight: 660;
  cursor: pointer;
}
.account-form-card > button:disabled {
  opacity: 0.55;
  cursor: wait;
}
.account-form-message {
  min-height: 0 !important;
  margin: 0;
  padding: 9px 11px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 560;
}
.account-form-message.error {
  background: color-mix(in srgb, var(--fz-negative) 9%, transparent);
  color: var(--fz-negative);
}
.account-form-message.success {
  background: var(--fz-accent-soft);
  color: var(--fz-accent);
}
@media (max-width: 1060px) {
  .account-form-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 720px) {
  .account-document {
    padding-block: 20px 32px;
  }
  .account-document-header h3 {
    font-size: 19px;
  }
  .account-form-grid {
    margin-top: 20px;
  }
}
</style>
