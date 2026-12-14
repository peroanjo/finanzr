import { describe, expect, it } from "vitest";
import { SUPPORTED_LOCALES, type MessageCatalog } from "./index";

const catalogModules = import.meta.glob<Record<string, MessageCatalog>>(
  ["./*Messages*.ts", "!./*.test.ts"],
  { eager: true },
);

const catalogs = Object.entries(catalogModules)
  .sort(([a], [b]) => a.localeCompare(b))
  .flatMap(([, mod]) => Object.entries(mod));

function flattenEntries(value: unknown, prefix = ""): Array<[string, unknown]> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return [[prefix, value]];
  }
  return Object.entries(value).flatMap(([key, child]) =>
    flattenEntries(child, prefix ? `${prefix}.${key}` : key),
  );
}

describe("translation catalogs", () => {
  it("discovers message catalog modules", () => {
    expect(catalogs.length).toBeGreaterThan(0);
  });

  for (const [name, catalog] of catalogs) {
    it(`${name} uses English as its source and has a complete Spanish translation`, () => {
      const englishSourceKeys = flattenEntries(catalog.en)
        .map(([key]) => key)
        .sort();
      expect(Object.keys(catalog)[0]).toBe("en");
      expect(
        flattenEntries(catalog["es-ES"])
          .map(([key]) => key)
          .sort(),
      ).toEqual(englishSourceKeys);
    });
  }

  for (const locale of SUPPORTED_LOCALES) {
    it(`keeps overlapping ${locale} keys identical across catalogs`, () => {
      const seen = new Map<string, { catalog: string; value: unknown }>();
      const conflicts: string[] = [];

      for (const [name, catalog] of catalogs) {
        for (const [key, value] of flattenEntries(catalog[locale])) {
          const existing = seen.get(key);
          if (!existing) {
            seen.set(key, { catalog: name, value });
          } else if (existing.value !== value) {
            conflicts.push(
              `${key}: ${existing.catalog}=${JSON.stringify(existing.value)} vs ${name}=${JSON.stringify(value)}`,
            );
          }
        }
      }

      expect(conflicts).toEqual([]);
    });
  }
});
