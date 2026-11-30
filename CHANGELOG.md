# Changelog

## 2.0.0

Rewrite for Home Assistant 2026.11.

### Fixed
- "Detected blocking call to load_default_certs / set_default_verify_paths"
  warnings at startup and on every websocket reconnect.
- HTTP clients were created per request and never closed (connection leak).

### Changed
- Removed the unmaintained `aiokevoplus` dependency (and with it `httpx`,
  `websockets`, `pkce` and `PyJWT`). The Kevo client now lives in the
  integration and uses Home Assistant's aiohttp session. No requirements remain.
- Requires Home Assistant 2026.11 or newer (uses `probatio` schemas).
- Config entry data lives in `runtime_data`. Push-only entities, so no
  `DataUpdateCoordinator`.
- Entities go unavailable while the Kevo push connection is down.
- Lock entity name follows the device name; battery sensor is diagnostic.
- The Kevo device id is now stored in the config entry, so it no longer changes
  when your password changes (1.x entries are migrated with the same id).

### Added
- Proper re-authentication flow (password only, account checked).
- Options changes reload automatically; stale devices are removed and can be
  deleted from the UI.
- Diagnostics download with credentials redacted.
- Translated error messages for failed lock/unlock commands.
- Tests (98% coverage), hassfest, HACS and lint/type-check CI.
