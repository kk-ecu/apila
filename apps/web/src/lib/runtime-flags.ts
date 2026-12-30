/**
 * Centralized runtime feature flags.
 *
 * Production safety rule:
 *   When NEXT_PUBLIC_DISABLE_MOCK_FALLBACK="true" (or in production builds unless
 *   NEXT_PUBLIC_ENABLE_DEMO_FALLBACK="true" is explicitly opted in), pages MUST
 *   surface real ErrorState banners instead of silently falling back to demo rows.
 */
export const ALLOW_DEMO_FALLBACK: boolean = (() => {
  if (process.env.NEXT_PUBLIC_DISABLE_MOCK_FALLBACK === "true") return false;
  if (process.env.NEXT_PUBLIC_ENABLE_DEMO_FALLBACK === "false") return false;
  if (process.env.NEXT_PUBLIC_ENABLE_DEMO_FALLBACK === "true") return true;
  return process.env.NODE_ENV !== "production";
})();
