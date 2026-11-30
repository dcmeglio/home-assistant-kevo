# Kevo Plus for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg?style=for-the-badge)](https://github.com/hacs/integration)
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

1. In HACS, add `https://github.com/AnthonyBe/home-assistant-kevo` as a custom
   repository (type: Integration) and install **Kevo Plus**.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration → Kevo Plus**.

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
