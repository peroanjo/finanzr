import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import type { Component } from "vue";
import { afterEach, beforeEach, describe, expect, it, type Mock } from "vitest";
import type { api } from "../api/client";
import ImportStatementDialog from "../components/ImportStatementDialog.vue";
import type { ImporterCatalogItem } from "../types/api";

type ApiHandler = (path: string, init?: RequestInit) => Promise<unknown>;
type ImporterFixture = Omit<ImporterCatalogItem, "input_kind"> & {
  input_kind: string;
};

export interface ImporterCatalogResilienceConfig {
  view: Component;
  apiMock: Mock<typeof api>;
  basePath: string;
  accountOneId: string;
  accountTwoId: string;
  secondAccountName: string;
  importer: ImporterFixture;
  importEndpointFor: (accountId: string) => string;
  primaryPositionName: string;
  accountOneOnlyPositionName: string;
  expectedPositionCount: number;
  secondAccountPositionName: string;
  expectedSecondAccountPositionCount: number;
  movementTypeSelector: string;
  movementFilterValue: string;
  expectedFilteredMovementCount: number;
  accountDialogSelector: string;
  prepareSecondAccount?: (fallback: ApiHandler) => ApiHandler;
}

const BAR = ".investment-account-bar";
const SELECT = `${BAR} select`;
const ALERT = `${BAR} [role="alert"]`;
const RETRY = `${ALERT} button`;
const LOADING = `${BAR} button[aria-busy="true"]:disabled`;
const DIALOG = ".import-statement-dialog";

function createDeferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

export function defineImporterCatalogResilienceTests(
  config: ImporterCatalogResilienceConfig,
) {
  const { apiMock, importer, accountOneId, accountTwoId } = config;
  const { primaryPositionName: primary, movementTypeSelector: filterSel } =
    config;
  let w: VueWrapper | null = null;

  const importButtons = () =>
    w!
      .findAll(`${BAR} button`)
      .filter((b) => b.text().trim() === "Importar extracto");

  const assertAccount = (which: 1 | 2) => {
    const [id, count, present, absent] =
      which === 1
        ? [accountOneId, config.expectedPositionCount, primary, ""]
        : [
            accountTwoId,
            config.expectedSecondAccountPositionCount,
            config.secondAccountPositionName,
            config.accountOneOnlyPositionName,
          ];
    if (which === 2) expect(window.location.search).toBe(`?account=${id}`);
    expect((w!.get(SELECT).element as HTMLSelectElement).value).toBe(id);
    expect(w!.find(".overview-error").exists()).toBe(false);
    const rows = w!.findAll(".fund-position-row");
    expect(rows).toHaveLength(count);
    expect(rows.filter((r) => r.text().includes(present))).toHaveLength(1);
    if (absent) expect(rows.some((r) => r.text().includes(absent))).toBe(false);
  };

  const assertPreserved = () => {
    assertAccount(1);
    expect(w!.find(".fund-inline-price-panel").exists()).toBe(true);
    expect(w!.get(".fund-position-row.active").text()).toContain(primary);
    expect(w!.get(filterSel).element).toHaveProperty(
      "value",
      config.movementFilterValue,
    );
    expect(w!.findAll(".movement-table tbody tr")).toHaveLength(
      config.expectedFilteredMovementCount,
    );
  };

  const selectPositionAndFilter = async () => {
    const row = w!
      .findAll(".fund-position-row")
      .find((r) => r.text().includes(primary));
    expect(row).toBeDefined();
    await row!.trigger("click");
    await flushPromises();
    await w!.get(filterSel).setValue(config.movementFilterValue);
    assertPreserved();
  };

  const assertImportBlocked = (errorText?: string) => {
    expect(importButtons()).toHaveLength(0);
    expect(w!.findComponent(ImportStatementDialog).exists()).toBe(false);
    expect(w!.find(LOADING).exists()).toBe(!errorText);
    expect(w!.find(ALERT).exists()).toBe(Boolean(errorText));
    if (errorText) {
      expect(w!.get(ALERT).text()).toContain(errorText);
      expect(w!.find(RETRY).exists()).toBe(true);
    }
  };

  const assertImportReady = async (accountId: string, label?: string) => {
    expect(w!.find(ALERT).exists()).toBe(false);
    expect(w!.find(LOADING).exists()).toBe(false);
    const opt = `select option[value="${importer.slug}"]`;
    expect(w!.get(config.accountDialogSelector).findAll(opt)).toHaveLength(1);
    const buttons = importButtons();
    expect(buttons).toHaveLength(1);
    const dialog = w!.findComponent(ImportStatementDialog);
    expect(dialog.exists()).toBe(true);
    expect(dialog.props()).toMatchObject({
      endpoint: config.importEndpointFor(accountId),
      accountId,
      importerLabel: importer.display_name,
    });
    await buttons[0].trigger("click");
    await w!.vm.$nextTick();
    const dialogs = document.body.querySelectorAll(DIALOG);
    expect(dialogs).toHaveLength(1);
    expect(dialogs[0].hasAttribute("open")).toBe(true);
    expect(dialogs[0].textContent).toContain(importer.display_name);
    if (label) expect(dialogs[0].textContent).toContain(label);
  };

  const retryContextual = async () => {
    const before = apiMock.mock.calls.length;
    await w!.get(RETRY).trigger("click");
    await flushPromises();
    expect(apiMock.mock.calls.slice(before)).toEqual([["/importers"]]);
  };

  const mountView = async (
    onImporters: () => Promise<ImporterFixture[]>,
    withSecondAccount = false,
    attachTo?: HTMLElement,
  ) => {
    const url = `${config.basePath}?account=${accountOneId}`;
    window.history.replaceState({}, "", url);
    const base = apiMock.getMockImplementation()! as ApiHandler;
    const fallback = withSecondAccount
      ? (config.prepareSecondAccount?.(base) ?? base)
      : base;
    apiMock.mockImplementation((async (path, init) => {
      const isGet = (init?.method ?? "GET").toUpperCase() === "GET";
      return path === "/importers" && isGet
        ? onImporters()
        : fallback(path, init);
    }) as typeof api);
    w = mount(config.view, { attachTo });
    await flushPromises();
  };

  describe("importer catalog resilience", () => {
    beforeEach(() => {
      apiMock.mockClear();
      for (const el of document.body.querySelectorAll(DIALOG)) el.remove();
    });
    afterEach(() => {
      w?.unmount();
      w = null;
    });

    it("shows positions while GET /importers is pending, preserves selection and filters, and enables import on resolve", async () => {
      const deferred = createDeferred<ImporterFixture[]>();
      await mountView(() => deferred.promise);
      assertAccount(1);
      assertImportBlocked();
      await selectPositionAndFilter();

      const callsBefore = apiMock.mock.calls.length;
      deferred.resolve([importer]);
      await flushPromises();
      expect(apiMock.mock.calls).toHaveLength(callsBefore);
      assertPreserved();
      await assertImportReady(accountOneId);
    });

    it("shows positions when GET /importers fails and restores import flow via contextual retry only", async () => {
      let shouldFail = true;
      await mountView(async () => {
        if (shouldFail) throw new Error("Importer catalog unavailable");
        return [importer];
      });
      assertAccount(1);
      assertImportBlocked("Importer catalog unavailable");
      await selectPositionAndFilter();

      shouldFail = false;
      await retryContextual();
      assertPreserved();
      await assertImportReady(accountOneId);
    });

    it("keeps the saved importer available while editing without a catalog", async () => {
      const retry = createDeferred<ImporterFixture[]>();
      let failed = false;
      await mountView(
        async () => {
          if (failed) return retry.promise;
          failed = true;
          throw new Error("Offline");
        },
        false,
        document.body,
      );
      const manage = w!
        .findAll(`${BAR} button`)
        .find((button) => button.text() === "Gestionar cuenta");
      await manage!.trigger("click");
      const dialog = w!.get(config.accountDialogSelector);
      const select = dialog.get('select:has(option[value="none"])');
      expect(select.element).toHaveProperty("value", importer.slug);
      await select.setValue("none");
      expect(select.findAll(`option[value="${importer.slug}"]`)).toHaveLength(
        1,
      );
      await select.setValue(importer.slug);
      expect(select.element).toHaveProperty("value", importer.slug);
      expect(select.attributes("aria-describedby")).toBe("catalog-status");
      const retryButton = dialog.get('#catalog-status[role="alert"] button');
      (retryButton.element as HTMLButtonElement).focus();
      await retryButton.trigger("click");
      expect(document.activeElement).toBe(select.element);
      expect(dialog.get("#catalog-status").attributes("role")).toBe("status");
      retry.resolve([importer]);
      await flushPromises();
      expect(select.attributes("aria-describedby")).toBeUndefined();
      expect(select.element).toHaveProperty("value", importer.slug);
    });

    it.each(["resolve", "reject"] as const)(
      "keeps the active account consistent when a pending GET /importers settles (%s) after switching accounts",
      async (outcome) => {
        const deferred = createDeferred<ImporterFixture[]>();
        let importerRequests = 0;
        await mountView(async () => {
          importerRequests += 1;
          return importerRequests === 1 ? deferred.promise : [importer];
        }, true);
        assertAccount(1);

        await w!.get(SELECT).setValue(accountTwoId);
        await flushPromises();
        expect(importerRequests).toBe(1);
        assertAccount(2);

        if (outcome === "resolve") deferred.resolve([importer]);
        else deferred.reject(new Error("Stale importer catalog failure"));
        await flushPromises();
        expect(importerRequests).toBe(1);
        assertAccount(2);

        if (outcome === "reject") {
          assertImportBlocked("Stale importer catalog failure");
          await retryContextual();
          expect(importerRequests).toBe(2);
          assertAccount(2);
        }
        await assertImportReady(accountTwoId, config.secondAccountName);
      },
    );

    it.each(["resolve", "reject"] as const)(
      "ignores late GET /importers settlement (%s) after unmount",
      async (outcome) => {
        const deferred = createDeferred<ImporterFixture[]>();
        await mountView(() => deferred.promise);
        w!.unmount();
        w = null;
        window.history.replaceState({}, "", "/app/resumen");
        const callsAfterUnmount = apiMock.mock.calls.length;

        if (outcome === "resolve") deferred.resolve([importer]);
        else deferred.reject(new Error("Importers failed after unmount"));
        await flushPromises();
        expect(apiMock.mock.calls).toHaveLength(callsAfterUnmount);
        expect(window.location.pathname).toBe("/app/resumen");
        expect(document.body.querySelector(DIALOG)).toBeNull();
      },
    );
  });
}

export function testSavedAssetAccountSwitch(
  view: Component,
  apiMock: Mock<typeof api>,
  accountId: string,
) {
  it("does not reopen a saved asset after a newer account load", async () => {
    const wrapper = mount(view);
    await flushPromises();
    const fallback = apiMock.getMockImplementation()!;
    const pending = createDeferred<void>();
    let pause = true;
    apiMock.mockImplementation(async (path, init) => {
      if (pause && path.startsWith("/investment-performance/")) {
        pause = false;
        await pending.promise;
      }
      return fallback(path, init);
    });
    try {
      await wrapper
        .get('.fund-position-row button[aria-label^="Editar activo"]')
        .trigger("click");
      await wrapper.get(".asset-editor-dialog form").trigger("submit");
      await flushPromises();
      expect(pause).toBe(false);
      await wrapper.get(SELECT).setValue(accountId);
      await flushPromises();
      const calls = apiMock.mock.calls.length;
      pending.resolve();
      await flushPromises();
      expect(apiMock.mock.calls.slice(calls)).toEqual([]);
    } finally {
      wrapper.unmount();
    }
  });
}
