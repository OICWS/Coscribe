import type { ProviderCatalogEntry, ProviderInfo } from "../../../types/settings";
import type { ProviderForm } from "./ProviderPage";

// The server routes a name that matches a built-in provider case-insensitively
// to the built-in branch, so the catalog is matched the same way.
export function findEntry(catalog: ProviderCatalogEntry[], name: string) {
  return catalog.find((e) => e.name.toLowerCase() === name.toLowerCase()) ?? null;
}

/** What is missing from the form before the server is asked, or null. A blank key keeps
 * the saved one, so it is missing only for a provider without one. */
export function formProblem(form: ProviderForm, catalog: ProviderCatalogEntry[], hasSavedKey: boolean): string | null {
  const name = form.name.trim();
  if (!name) return "Name cannot be blank.";
  if (!form.apiKey.trim() && !hasSavedKey) return "API key cannot be blank.";
  if (!findEntry(catalog, name)?.builtin && !form.baseUrl.trim()) return "Base URL cannot be blank.";
  if (form.apiFormat === "azure" && !form.apiVersion?.trim()) return "Enter the Azure API version.";
  if (filledHeaders(form)?.some((h) => !h.name)) return "Enter a name for each extra request header.";
  // The model picker offers only the models turned on.
  if (form.models.length === 0) return "Turn on at least one model.";
  return null;
}

/** A header a custom provider's requests carry; "{session_id}" in the value becomes the
 * conversation's own id. */
export type ProviderHeader = NonNullable<ProviderInfo["extra_headers"]>[number];

/** The extra headers to send, rows left blank dropped; undefined keeps the saved ones. */
function filledHeaders(form: ProviderForm): ProviderHeader[] | undefined {
  return form.extraHeaders
    ?.map((h) => ({ name: h.name.trim(), value: h.value.trim() }))
    .filter((h) => h.name || h.value);
}

export function providerConnection(form: ProviderForm) {
  return {
    name: form.name.trim(),
    base_url: form.baseUrl.trim(),
    api_key: form.apiKey.trim(),
    api_format: form.apiFormat,
    api_version: form.apiVersion?.trim(),
    extra_headers: filledHeaders(form),
  };
}

/** Mirrors `_is_opencode_go` in runtime/provider_config.py, which adds this provider's session
 * header to every request. */
export function isOpenCodeGo(baseUrl: string): boolean {
  try {
    const url = new URL(baseUrl.trim());
    const path = url.pathname.replace(/\/+$/, "");
    return url.hostname === "opencode.ai" && (path === "/inference/go" || path.startsWith("/inference/go/"));
  } catch {
    return false;
  }
}
