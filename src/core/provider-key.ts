/**
 * The provider an endpoint belongs to, for spreading results across providers and for host breadth.
 * A crawl record's provider is its host. A catalog listing's is its vendor: every Treg listing shares
 * treg.to and every Orthogonal listing shares mono.orthogonal.com, so the host says nothing about who
 * serves the call.
 */
export function providerKeyOf(ep: { origin?: string; catalog?: { vendor: string } }): string {
  if (ep.catalog) return `vendor:${ep.catalog.vendor}`;
  return (ep.origin ?? "").replace(/^https?:\/\//, "").split("/")[0] ?? "";
}

/** Text a named source ("…on reddit") is matched against: the address, plus the vendor for a listing. */
export function sourceTextOf(ep: { origin?: string; path?: string; catalog?: { vendor: string } }): string {
  return `${ep.origin ?? ""} ${ep.path ?? ""} ${ep.catalog?.vendor ?? ""}`.toLowerCase();
}
