export function syncAccountUrl(account: string) {
  const url = new URL(window.location.href);
  if (account === "all") url.searchParams.delete("account");
  else url.searchParams.set("account", account);
  window.history.replaceState(window.history.state, "", url);
}
