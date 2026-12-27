import { config, flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import SettingsInstallationPreferencesPanel from "./SettingsInstallationPreferencesPanel.vue";
import { createTestI18n, mountWithTestI18n } from "./testI18n";

const locales = [
  { code: "es-ES" as const, label: "Español" },
  { code: "en" as const, label: "English" },
];

const starterKits = [
  {
    key: "classic",
    name: "Clásico",
    description: "Las secciones originales de Finanzr.",
    template_keys: ["savings", "funds"],
  },
  {
    key: "simple_saver",
    name: "Ahorro sencillo",
    description: "Saldos de ahorro y efectivo.",
    template_keys: ["savings", "checking_liquidity"],
  },
];

describe("SettingsInstallationPreferencesPanel", () => {
  it("emits installation language changes from the local draft", async () => {
    const wrapper = mountWithTestI18n(SettingsInstallationPreferencesPanel, {
      props: {
        mode: "installation",
        canAdminister: true,
        supportedLocales: locales,
        installationLanguage: "es-ES",
        installationBusy: false,
        installationError: "",
        installationSuccess: "",
      },
    });

    await wrapper.find('input[value="en"]').setValue();
    await wrapper.get("form").trigger("submit");
    expect(wrapper.emitted("saveInstallationLanguage")?.[0]).toEqual(["en"]);
  });

  it("emits starter kit updates and gates them for non-admins without showing installation IRPF controls", async () => {
    const wrapper = mountWithTestI18n(SettingsInstallationPreferencesPanel, {
      props: {
        mode: "crowdfunding",
        canAdminister: true,
        defaultStarterKit: "classic",
        starterKits,
        starterKitBusy: false,
        starterKitError: "",
        starterKitSuccess: "",
      },
    });

    expect(wrapper.find(".tax-rate-field").exists()).toBe(false);
    expect(wrapper.get(".effective-language strong").text()).toBe("Clásico");

    await wrapper.get(".starter-kit-field select").setValue("simple_saver");
    expect(wrapper.text()).toContain("Saldos de ahorro y efectivo.");
    await wrapper
      .get('form[aria-label="Kit inicial predeterminado"]')
      .trigger("submit");
    expect(wrapper.emitted("saveStarterKit")?.[0]).toEqual(["simple_saver"]);

    await wrapper.setProps({ canAdminister: false });
    expect(
      wrapper.get(".starter-kit-field select").attributes("disabled"),
    ).toBe("");
    expect(wrapper.find(".withholding-form-row button").exists()).toBe(false);
  });

  it("reloads starter kit labels when locale changes under KeepAlive", async () => {
    const testI18n = createTestI18n();
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => ({
        templates: [],
        starter_kits:
          testI18n.global.locale.value === "en"
            ? [
                {
                  key: "classic",
                  name: "Classic",
                  description: "Original Finanzr sections.",
                  template_keys: ["savings"],
                },
              ]
            : [
                {
                  key: "classic",
                  name: "Clásico",
                  description: "Las secciones originales de Finanzr.",
                  template_keys: ["savings"],
                },
              ],
      }),
    }));
    vi.stubGlobal("fetch", fetchMock);

    const previousPlugins = config.global.plugins;
    config.global.plugins = [];
    const wrapper = mount(SettingsInstallationPreferencesPanel, {
      props: {
        mode: "crowdfunding",
        canAdminister: true,
        defaultStarterKit: "classic",
      },
      global: {
        plugins: [[testI18n, { globalInstall: false }]],
      },
    });
    config.global.plugins = previousPlugins;

    await flushPromises();
    expect(wrapper.get(".starter-kit-field select").text()).toContain(
      "Clásico",
    );

    testI18n.global.locale.value = "en";
    await flushPromises();
    expect(wrapper.get(".starter-kit-field select").text()).toContain(
      "Classic",
    );
    expect(fetchMock).toHaveBeenCalledTimes(2);
    wrapper.unmount();
  });
});
