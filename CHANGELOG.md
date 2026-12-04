# Changelog

## 2.1.0

### Added
- **Reconfigure:** change the email address or password of the Kevo account
  from the integration's ⋮ menu, without removing it. Signing in to a
  different Kevo account is refused, so locks, devices and entities stay intact.

### Fixed
- After a failed sign-in, the setup and reconfigure forms re-fill only the
  email address; the typed password is no longer sent back to the browser.

### Changed
- Set-up, unload and migration follow the Home Assistant 2026.11+ pattern:
  they return nothing and raise translated errors instead of returning
  True/False. Unloading uses `async_unload_platforms_or_raise`.
- README rewritten for the Marketplace listing: supported devices, how updates
  work, examples, known limitations, troubleshooting and removal. GitHub-only
  parts (badges, install steps, development) are hidden in the Marketplace.
  The switching guide now reflects that Home Assistant restores devices and
  entities when the integration is set up again.
- CI also tests against the newest Home Assistant release, betas included.

Requires Home Assistant 2026.11 or newer (unchanged); tested on 2026.11.3 and
2026.12.0.

## 2.0.2

### Changed
- Credit the projects this integration builds on: the MIT license notice for
  aiokevoplus / pykevoplus (cseelye) now ships with the Kevo client code, plus
  a repository `THIRD_PARTY_NOTICES.md` and a README credits section.
- CI: skip the Marketplace catalog's license check, which only applies to the
  public catalog.

## 2.0.1

### Changed
- New integration icon: a round metal deadbolt face with a glowing blue ring
  and keyhole. Original artwork (no third-party names or logos); it works on
  light and dark themes, so the separate dark variants were removed. The
  generator lives in `scripts/make_lock_icon.py`.

## 2.0.0

Rewrite for Home Assistant 2026.11.

### Fixed
- "Detected blocking call to load_default_certs / set_default_verify_paths"
  warnings at startup and on every websocket reconnect.
- HTTP clients were created per request and never closed (connection leak).
- Lock state reported over REST as jammed with no position (`BoltJam`), or
  missing/unrecognised, is now unknown instead of "unlocked". (A jam still
  shows as Jammed.)

### Changed
- Removed the unmaintained `aiokevoplus` dependency (and with it `httpx`,
  `websockets`, `pkce` and `PyJWT`). The Kevo client now lives in the
  integration and uses Home Assistant's aiohttp session. No requirements remain.
- Requires Home Assistant 2026.11 or newer (uses `probatio` schemas).
- Config entry data lives in `runtime_data`. Push-only entities, so no
  `DataUpdateCoordinator`.
- Entities go unavailable while the Kevo push connection is down. After a
  reconnect, lock state is refreshed over REST before they come back, so
  changes missed during the outage are picked up.
- A websocket push that arrives while lock state is being fetched is no
  longer overwritten by the (older) fetched state. Only the fields the push
  set (position or battery) are kept; the rest of the fresh state applies.
- Lock state is refreshed every time the push connection (re)connects, before
  entities become available. If that refresh fails, entities stay unavailable
  and it is retried with backoff, instead of showing old state.
- A lock the Kevo cloud stops listing shows as unavailable until it returns;
  a selected lock missing when the integration starts gets its entities as
  soon as it is listed, without a reload.
- Unexpected websocket message shapes or values (including non-finite battery
  levels) are ignored instead of stopping push updates.
- Lock state refreshes run one at a time, so an older snapshot can't
  overwrite a newer one.
- If saved credentials or a token refresh ever sign in to a different Kevo
  account, the integration asks you to re-authenticate.
- Entities never come back as available after the integration is unloaded.
- Devices are only removed when you deselect a lock in Configure, never because
  a lock was missing from one cloud response.
- Lock entity name follows the device name; battery sensor is diagnostic.
- The Kevo device id is now stored in the config entry, so it no longer changes
  when your password changes (1.x entries are migrated with the same id).

### Added
- Proper re-authentication flow (password only, account checked).
- Options changes reload automatically; stale devices are removed and can be
  deleted from the UI.
- Diagnostics download with credentials, lock IDs and lock names redacted
  (also works when setup failed).
- Translated error messages for failed lock/unlock commands.
- Published for the Home Assistant Marketplace: brand images in the
  integration's `brand/` folder, finished translations only (no
  `strings.json`), manifest categories, and My Home Assistant buttons.
- Tests (98% coverage), hassfest, Marketplace (HACS action) and lint/type-check
  CI.
