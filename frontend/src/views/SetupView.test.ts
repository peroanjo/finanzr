import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import SetupView from "./SetupView.vue";
import { i18n } from "../i18n";

const storage = new Map<string, string>();
const sessionStorageValues = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (key: string) => storage.get(key) ?? null,
  setItem: (key: string, value: string) => storage.set(key, value),
});
vi.stubGlobal("sessionStorage", {
  clear: () => sessionStorageValues.clear(),
  getItem: (key: string) => sessionStorageValues.get(key) ?? null,
  setItem: (key: string, value: string) => sessionStorageValues.set(key, value),
  removeItem: (key: string) => sessionStorageValues.delete(key),
});

const completeSetup = vi.fn();
const push = vi.fn();

vi.mock("../stores/session", () => ({
  useSessionStore: () => ({ completeSetup }),
}));
vi.mock("vue-router", () => ({
  useRouter: () => ({ push }),
}));

describe("SetupView", () => {
  beforeEach(() => {
    completeSetup.mockReset();
    push.mockReset();
    sessionStorage.clear();
    localStorage.setItem("finanzr-language", "es-ES");
    i18n.global.locale.value = "es-ES";
  });

  it("creates the first administrator account with name and base currency", async () => {
    completeSetup.mockResolvedValue(undefined);
    const wrapper = mount(SetupView);

    const currencySelect = wrapper.get('select[name="base_currency"]');
    expect((currencySelect.element as HTMLSelectElement).value).toBe("EUR");
    expect(currencySelect.text()).toContain("USD");

    await wrapper.get('input[name="display_name"]').setValue("Ada Lovelace");
    await wrapper.get('input[name="email"]').setValue("ada@example.test");
    await currencySelect.setValue("USD");
    await wrapper
      .get('input[name="password"]')
      .setValue("contraseña-muy-segura-2026");
    await wrapper
      .get('input[name="password_confirmation"]')
      .setValue("contraseña-muy-segura-2026");
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(completeSetup).toHaveBeenCalledWith({
      display_name: "Ada Lovelace",
      email: "ada@example.test",
      base_currency: "USD",
      password: "contraseña-muy-segura-2026",
      password_confirmation: "contraseña-muy-segura-2026",
      language: "es-ES",
    });
    expect(push).toHaveBeenCalledWith("/");
  });

  it("validates password length and confirmation before calling the API", async () => {
    const wrapper = mount(SetupView);

    await wrapper.get('input[name="display_name"]').setValue("Ada Lovelace");
    await wrapper.get('input[name="email"]').setValue("ada@example.test");
    await wrapper.get('input[name="password"]').setValue("corta");
    await wrapper.get('input[name="password_confirmation"]').setValue("corta");
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(wrapper.get('[role="alert"]').text()).toContain("12 caracteres");
    expect(completeSetup).not.toHaveBeenCalled();

    await wrapper
      .get('input[name="password"]')
      .setValue("contraseña-muy-segura-2026");
    await wrapper
      .get('input[name="password_confirmation"]')
      .setValue("otra-contraseña-segura-2026");
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(wrapper.get('[role="alert"]').text()).toContain("no coinciden");
    expect(completeSetup).not.toHaveBeenCalled();
  });

  it("shows API errors and allows switching to English", async () => {
    completeSetup.mockRejectedValue(
      new Error("Initial setup has already been completed"),
    );
    const wrapper = mount(SetupView);

    await wrapper.get(".login-language-picker select").setValue("en");
    await flushPromises();

    expect(wrapper.get(".login-panel h2").text()).toBe(
      "Create administrator account",
    );

    await wrapper.get('input[name="display_name"]').setValue("Ada Lovelace");
    await wrapper.get('input[name="email"]').setValue("ada@example.test");
    await wrapper
      .get('input[name="password"]')
      .setValue("a-very-safe-admin-password-2026");
    await wrapper
      .get('input[name="password_confirmation"]')
      .setValue("a-very-safe-admin-password-2026");
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(completeSetup).toHaveBeenCalledWith(
      expect.objectContaining({ language: "en", base_currency: "EUR" }),
    );
    expect(wrapper.get('[role="alert"]').text()).toContain(
      "Initial setup has already been completed",
    );
    expect(push).not.toHaveBeenCalled();
  });

  it("updates the live workspace preview and switches light/dark theme", async () => {
    const wrapper = mount(SetupView);

    expect(wrapper.get(".fz-login").attributes("data-theme")).toBe("light");
    await wrapper.get(".fz-theme-toggle").trigger("click");
    expect(wrapper.get(".fz-login").attributes("data-theme")).toBe("dark");
    expect(localStorage.getItem("finanzr-theme")).toBe("dark");

    await wrapper.get('input[name="display_name"]').setValue("Familia Pérez");
    await wrapper.get('select[name="base_currency"]').setValue("GBP");

    expect(wrapper.get(".fz-setup-identity-copy strong").text()).toBe(
      "Familia Pérez",
    );
    expect(wrapper.get(".fz-setup-avatar").text()).toBe("FP");
    expect(wrapper.get(".fz-currency-badge").text()).toBe("GBP");
  });
});
