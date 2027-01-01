<script setup lang="ts">
import { useI18n } from "vue-i18n";
import type { ImporterCatalogItem } from "../../types/api";

defineProps<{
  selectedImporter: ImporterCatalogItem | null;
}>();

const { t } = useI18n();
</script>

<template>
  <article v-if="selectedImporter" class="importer-document">
    <header class="document-header">
      <div>
        <p>
          {{
            t("settings.importContract", {
              target: selectedImporter.target_label,
            })
          }}
        </p>
        <h3>{{ selectedImporter.display_name }}</h3>
        <span>{{ t("common.configured") }}</span>
      </div>
      <code>{{ selectedImporter.slug }}</code>
    </header>

    <p class="document-description">
      {{ selectedImporter.description }}
    </p>
    <div class="source-note">
      <p>
        <strong>{{ t("settings.howToGetIt") }}</strong
        >{{ selectedImporter.source_instructions }}
      </p>
    </div>

    <section class="document-section">
      <header>
        <div>
          <h4>{{ t("settings.supportedFormats") }}</h4>
        </div>
        <span>{{ selectedImporter.formats.length }}</span>
      </header>
      <div class="format-grid">
        <div v-for="format in selectedImporter.formats" :key="format.extension">
          <span>{{ format.extension.replace(".", "").toUpperCase() }}</span>
          <p>
            <strong>{{ format.label }}</strong
            ><small>{{ format.description }}</small>
          </p>
        </div>
      </div>
    </section>

    <section class="document-section fields-section">
      <header>
        <div>
          <h4>{{ t("settings.expectedStructure") }}</h4>
        </div>
        <span>
          {{
            t("settings.fieldsSummary", {
              fields: selectedImporter.fields.length,
              required: selectedImporter.required_fields.length,
            })
          }}
        </span>
      </header>
      <div class="field-table">
        <div class="field-head">
          <span>{{ t("settings.field") }}</span
          ><span>{{ t("settings.expectedContent") }}</span
          ><span>{{ t("settings.example") }}</span>
        </div>
        <div
          v-for="field in selectedImporter.fields"
          :key="field.name"
          class="field-row"
        >
          <div>
            <b v-if="field.position">{{
              String(field.position).padStart(2, "0")
            }}</b>
            <span>
              <strong>{{ field.label }}</strong
              ><code>{{ field.name }}</code>
            </span>
          </div>
          <p>
            {{ field.description }}
            <em>{{
              field.required ? t("common.required") : t("common.optional")
            }}</em>
          </p>
          <code :data-label="t('settings.example')">{{ field.example }}</code>
        </div>
      </div>
    </section>

    <section class="document-section rules-section">
      <header>
        <div>
          <h4>{{ t("settings.importerRules") }}</h4>
        </div>
      </header>
      <ul>
        <li v-for="rule in selectedImporter.rules" :key="rule">
          {{ rule }}
        </li>
      </ul>
    </section>
  </article>
</template>

<style scoped>
.importer-document {
  padding: 28px var(--gutter) 42px;
  font-size: 13.5px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.document-header,
.document-section header {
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
.document-header p {
  margin-bottom: 4px;
  color: var(--fz-muted);
  font-size: 11.5px;
  font-weight: 650;
}
.document-section header > span,
code,
small,
em,
b {
  color: var(--fz-muted);
  font-size: 12px;
}
.document-header h3 {
  display: inline;
  font-size: 21px;
  line-height: 1.25;
  letter-spacing: -0.03em;
  font-weight: 680;
}
.document-header > div > span {
  display: inline-block;
  margin-left: 12px;
  color: var(--selected);
  font-size: 12px;
}
.document-description {
  margin-top: 12px;
}
.source-note {
  margin-top: 18px;
  color: var(--fz-muted);
}
.source-note strong {
  display: block;
  color: var(--fz-ink);
  font-weight: 650;
}
.document-section {
  margin-top: 28px;
}
.document-section header {
  padding-bottom: 8px;
  border-bottom: 1px solid var(--fz-line);
}
h4 {
  font-size: 15.5px;
  font-weight: 660;
  letter-spacing: -0.02em;
}
.format-grid > div {
  display: flex;
  align-items: baseline;
  gap: 14px;
  padding-top: 10px;
}
.format-grid > div > span {
  color: var(--selected);
  font:
    600 12px "IBM Plex Mono",
    monospace;
}
.format-grid strong,
.field-row strong {
  font-weight: 650;
}
.format-grid small {
  display: block;
}
.field-head,
.field-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.5fr) minmax(0, 1fr);
  gap: 18px;
  padding: 13px 0;
  border-bottom: 1px solid var(--fz-line);
}
.field-head {
  color: var(--fz-muted);
  font-size: 12px;
  padding: 8px 0;
}
.field-row > div {
  display: flex;
  gap: 9px;
  align-items: baseline;
}
.field-row code,
.field-row em {
  display: block;
  font-style: normal;
}
.field-row > code {
  color: var(--fz-ink);
}
.field-row b {
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}
ul {
  padding-left: 18px;
}
li + li {
  margin-top: 6px;
}
li::marker {
  color: var(--fz-accent);
}
@media (max-width: 720px) {
  .importer-document {
    padding-block: 20px 32px;
  }
  .document-header h3 {
    font-size: 19px;
  }
  .document-header > div > span {
    display: block;
    margin: 4px 0 0;
  }
  .field-head {
    display: none;
  }
  .field-row {
    grid-template-columns: 1fr;
    gap: 6px;
  }
  .field-row > code::before {
    content: attr(data-label) " · ";
    color: var(--fz-muted);
  }
  .field-row em {
    display: inline;
    margin-left: 8px;
  }
}
</style>
