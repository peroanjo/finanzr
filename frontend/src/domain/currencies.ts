export const WORKSPACE_CURRENCIES = [
  "EUR",
  "USD",
  "GBP",
  "CHF",
  "JPY",
  "CAD",
  "AUD",
  "NZD",
  "SEK",
  "NOK",
  "DKK",
  "PLN",
  "CZK",
  "MXN",
  "BRL",
  "ARS",
  "CLP",
  "COP",
  "PEN",
  "CNY",
  "HKD",
  "SGD",
  "INR",
] as const;

export function currencyDisplayName(code: string, locale: string): string {
  try {
    const names = new Intl.DisplayNames([locale], { type: "currency" });
    const resolved = names.of(code);
    if (!resolved) return code;
    return resolved.charAt(0).toUpperCase() + resolved.slice(1);
  } catch {
    return code;
  }
}

export function currencyOptionLabel(code: string, locale: string): string {
  const name = currencyDisplayName(code, locale);
  return name === code ? code : `${code} — ${name}`;
}
