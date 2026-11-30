# Kevo Plus for Home Assistant

[![Open in the Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=AnthonyBe&repository=home-assistant-kevo&category=integration)
[![Add the integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=kevo_plus)

[![Validate](https://github.com/AnthonyBe/home-assistant-kevo/actions/workflows/validate.yml/badge.svg)](https://github.com/AnthonyBe/home-assistant-kevo/actions/workflows/validate.yml)

Control Kwikset / Baldwin Kevo smart locks through the Kevo Plus cloud.
State changes are pushed over a websocket, so there is no polling.

Maintained fork of [dcmeglio/home-assistant-kevo](https://github.com/dcmeglio/home-assistant-kevo).
Version 2.0 is a rewrite for current Home Assistant releases. It has **no
third-party Python dependencies**: the Kevo cloud client lives in the
integration and uses Home Assistant's own aiohttp session. That fixes the
"Detected blocking call to load_default_certs / set_default_verify_paths"
warnings that the old `aiokevoplus` library caused.

## What you need

- Home Assistant **2026.11** or newer
- A Kevo smart lock and a Kevo Plus gateway
- A mykevo.com account using the new Kevo login, with Admin eKeys for the locks

## Install

Kevo Plus is a community integration, installed from the Home Assistant
Marketplace (**Settings → Marketplace**, built in since 2026.11; it replaces
HACS).

1. Use the **Open in the Marketplace** button above, or in the Marketplace
   choose **Add from link** and enter
   `https://github.com/AnthonyBe/home-assistant-kevo`. (Adding a repository
   from a link needs the Marketplace's GitHub connection.)
2. Install **Kevo Plus**. A new install can be set up straight away; updates
   need a restart, which the Marketplace offers through a repair.
3. Use the **Add the integration** button above, or go to **Settings →
   Devices & services → Add integration → Kevo Plus**.

### Coming from dcmeglio/home-assistant-kevo

Both repositories install the `kevo_plus` domain. The Marketplace will not
install a second repository for a domain that is already installed, and it
will not uninstall an integration that is still configured. There is no
built-in way to switch repositories and keep your setup. Choose one:

- **Start fresh (supported):** in the Marketplace, open the old repository,
  choose **Delete and uninstall**, restart, then install this repository and
  set the integration up again. This deletes the old devices and entities.
  New entity IDs follow the 2.0 names (for example `lock.front_door` rather
  than `lock.front_door_lock`), so update automations and dashboards, or
  rename the entities back.
- **Keep your setup (manual, not managed by the Marketplace):** back up, then
  replace the files in `config/custom_components/kevo_plus/` with this
  repository's `custom_components/kevo_plus/` and restart. The config entry
  is migrated in place and entity IDs and history are kept. The Marketplace
  still lists the old repository as installed and will not offer this
  repository's updates; never accept an "update" from the old repository,
  as it would put 1.x back.

## Entities

Each lock becomes a device with:

| Entity | Notes |
| --- | --- |
| Lock | Lock / unlock, with locking, unlocking and jammed states |
| Battery | Battery level in % (diagnostic) |

Entities show as unavailable while the push connection to the Kevo cloud is
down. The connection reconnects with backoff.

## Options

**Configure** on the integration lets you choose which locks to include.
Devices for deselected locks are removed automatically.

If Kevo stops accepting your password, Home Assistant shows a
re-authentication prompt. Only the password is asked for again.

## Upgrading from 1.x

Upgrading keeps your existing config entry, entity IDs and history. The entry
is migrated on first start. Two visible changes:

- The lock entity's friendly name is now just the device name (for example
  "Front Door" instead of "Front Door Lock"). Entity IDs don't change.
- The battery sensor is now named "Battery" and marked as diagnostic.

## Credits

Based on [dcmeglio/home-assistant-kevo](https://github.com/dcmeglio/home-assistant-kevo).
The Kevo cloud client is derived from aiokevoplus / pykevoplus by cseelye and
Dominick Meglio (MIT); see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

<!-- ha-marketplace:exclude-start -->
## Development

```bash
python3.14 -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
ruff check . && ruff format --check .
mypy --strict --ignore-missing-imports custom_components/kevo_plus
pytest
```

Tests use the official `pytest-homeassistant` package pinned to the same Home
Assistant release.
<!-- ha-marketplace:exclude-end -->
