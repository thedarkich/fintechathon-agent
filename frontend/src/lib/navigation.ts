/** Shared section identity for desktop, mobile and product details. */
export function workspaceSection(pathname: string): string {
  if (pathname.startsWith('/fund/')) return '/wealth'
  if (pathname.startsWith('/stock/')) return '/markets'
  if (pathname.startsWith('/confirm/')) return '/assistant'
  return '/' + pathname.split('/')[1]
}
export const MOBILE_PRIMARY = ['/home', '/wealth', '/markets', '/assistant']
