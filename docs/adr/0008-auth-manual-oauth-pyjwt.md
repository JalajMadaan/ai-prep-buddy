# ADR 0008: Auth — manual GitHub OAuth + PyJWT cookie instead of Authlib

- **Status:** accepted
- **Date:** 2026-12-11
- **Milestone / ticket:** M7-T1

## Context
M7-T1 adds real login: GitHub OAuth, a session as a JWT in an HttpOnly cookie, and
CSRF protection. The build plan names **Authlib**. Authlib's Starlette OAuth client
keeps the OAuth `state` (and the in-flight request) in a **server-side session**,
which means adding `SessionMiddleware` and a second signed session cookie purely to
carry `state` across the redirect. Our design is otherwise stateless (the session
lives entirely in a self-contained JWT cookie), so a server-side session just to
hold `state` is friction, and Authlib's integration object is awkward to unit-test
without a running app.

## Options considered
1. **Authlib Starlette client (as specced).** Batteries-included OAuth; but pulls
   in `SessionMiddleware` + server-side session state, and mocking it in unit tests
   is heavy.
2. **Manual authorization-code flow (httpx) + PyJWT.** The GitHub flow is three HTTP
   calls behind a small `GitHubOAuth` adapter; `state` becomes a short-lived
   **signed JWT** (stateless, forge-proof — an attacker can't mint a valid state,
   which is what stops login CSRF). PyJWT signs/verifies the session token. More
   code, but no server-side session, fewer moving parts, and every piece
   (token funcs, CSRF rule, adapter URL) is a pure unit test.
3. **A hosted auth provider (Auth0/Clerk).** Least code, but a new external
   dependency and account, and overkill for a single-provider (GitHub) login.

## Decision
Take **option 2**: implement the GitHub authorization-code flow directly with httpx
behind an injectable `GitHubOAuth` adapter, carry OAuth `state` as a signed
short-lived JWT, and use PyJWT (HS256) for the session cookie. CSRF uses a
double-submit cookie + `X-CSRF-Token` header (a pure `csrf_ok` check in a thin
middleware), exempt under `DEV_AUTH` and for safe methods / `/v1/auth/*`.

## Consequences
- **Easier:** stateless (no SessionMiddleware, no server-side session store); the
  whole flow is unit-testable with a fake adapter and no network; one small
  dependency (`pyjwt`) instead of Authlib + its session machinery; the id always
  comes from the verified token, never the body.
- **Harder / risk:** we own the OAuth code path (token exchange, error handling) —
  if we add more providers it's more bespoke code than Authlib's registry would be;
  revisit Authlib (or a provider) if we add Google/Microsoft logins.
- **Measure / revisit:** keep `DEV_AUTH=true` as the local/test default so nothing
  depends on live GitHub; switch the hosted deploy to `DEV_AUTH=false` with real
  credentials. The frontend must send `credentials: "include"` + the CSRF header on
  mutations once dev auth is off (wired in the deploy/frontend ticket).
