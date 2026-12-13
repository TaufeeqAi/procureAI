/**
 * A full page load to `path`, used after the session changes (signing in or
 * out, starting the demo, joining or creating a company). It makes the
 * server re-read the session cookies and drops every client-side cache of
 * the old session, which a client-side route change would keep.
 */
export function reloadTo(path: string): void {
  window.location.assign(path);
}
