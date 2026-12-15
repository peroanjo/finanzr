import { computed, onScopeDispose, ref } from "vue";
import { api, isWorkspaceContextChangedError } from "../api/client";
import type { ImporterCatalogItem } from "../types/api";

type AccountImporterRef = {
  importer_slug?: string | null;
  importer_name?: string | null;
} | null;

export function hasAccountImporter(account: AccountImporterRef): boolean {
  return Boolean(account?.importer_slug && account.importer_slug !== "none");
}

export function buildImporterOptions(
  importers: ImporterCatalogItem[],
  account: AccountImporterRef,
) {
  const selectedSlug = account?.importer_slug;
  const options = importers.map((item) => ({
    slug: item.slug,
    label: item.display_name,
  }));
  if (
    selectedSlug &&
    selectedSlug !== "none" &&
    !options.some((item) => item.slug === selectedSlug)
  ) {
    options.unshift({
      slug: selectedSlug,
      label: account?.importer_name || selectedSlug,
    });
  }
  return options;
}

export function useImporterCatalog(
  target: string,
  fallbackError: () => string,
) {
  const items = ref<ImporterCatalogItem[]>([]);
  const loading = ref(false);
  const error = ref("");
  const compatibleImporters = computed(() =>
    items.value.filter((item) => item.target === target),
  );
  let loaded = false;
  let disposed = false;

  async function load() {
    if (disposed || loading.value || loaded) return;
    loading.value = true;
    error.value = "";
    let superseded = false;
    try {
      const nextItems = await api<ImporterCatalogItem[]>("/importers");
      if (disposed) return;
      items.value = nextItems;
      loaded = true;
    } catch (reason) {
      if (disposed) return;
      if (isWorkspaceContextChangedError(reason)) {
        superseded = true;
        return;
      }
      error.value =
        reason instanceof Error && reason.message
          ? reason.message
          : fallbackError();
    } finally {
      if (!disposed && !superseded) loading.value = false;
    }
  }

  onScopeDispose(() => {
    disposed = true;
  }, true);

  return { compatibleImporters, loading, error, load };
}
