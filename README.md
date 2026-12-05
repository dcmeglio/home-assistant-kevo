# Kevo Plus for Home Assistant

<!-- ha-marketplace:exclude-start -->
[![Open in the Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=AnthonyBe&repository=home-assistant-kevo&category=integration)
[![Add the integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=kevo_plus)

[![Validate](https://github.com/AnthonyBe/home-assistant-kevo/actions/workflows/validate.yml/badge.svg)](https://github.com/AnthonyBe/home-assistant-kevo/actions/workflows/validate.yml)
<!-- ha-marketplace:exclude-end -->

<a href="https://www.buymeacoffee.com/AnthonyBe" target="_blank"><img src="https://cdn.buymeacoffee.com/buttons/default-orange.png" alt="Buy Me A Coffee" height="28" width="119"></a>

Lock, unlock and monitor Kwikset **Kevo** smart locks from Home
Assistant, through the Kevo Plus cloud. Lock changes are pushed to Home
Assistant as they happen, so there is no polling.

Maintained fork of [dcmeglio/home-assistant-kevo](https://github.com/dcmeglio/home-assistant-kevo),
rewritten in 2.0 for current Home Assistant releases. It has **no third-party
Python dependencies**: the Kevo cloud client is part of the integration and
uses Home Assistant's own HTTP session.

## Supported devices

- Kwikset Kevo Bluetooth deadbolts (1st and 2nd generation) paired with a
  **Kevo Plus** gateway (hub). Other locks that appear in your mykevo.com
  account should work the same way, but only Kwikset Kevo has been tested.
- Locks are reached only through the Kevo cloud (mykevo.com). Locks without a
  Kevo Plus gateway, and other Kwikset lines such as Halo or Aura, are not
  supported.

## What you need

- Home Assistant **2026.11** or newer
- A Kevo lock paired with a Kevo Plus gateway that is online
- A mykevo.com account using the current Kevo sign-in, holding **Admin
  eKeys** for the locks you want to control

<!-- ha-marketplace:exclude-start -->
## Install

Kevo Plus is a community integration, installed from the Home Assistant
Marketplace (**Settings → Marketplace**, built in since 2026.11; it replaces
HACS).

1. Use the **Open in the Marketplace** button above, or in the Marketplace
   choose **Add from link** and enter
   `https://github.com/AnthonyBe/home-assistant-kevo`.
2. Install **Kevo Plus**.
<!-- ha-marketplace:exclude-end -->

## Set up

1. Go to **Settings → Devices & services → Add integration → Kevo Plus**.
2. Sign in with your mykevo.com email address and password.
3. Choose the locks to add. Each becomes a device.

### Settings you can change later

| Where | What |
| --- | --- |
| Kevo Plus → **Configure** | Which locks are included. Devices for locks you deselect are removed. |
| Kevo Plus → ⋮ → **Reconfigure** | The email address or password for the same Kevo account. |
| Re-authentication prompt | Shown automatically if Kevo stops accepting the saved password. |

## Entities

Each lock is a device with:

| Entity | Description |
| --- | --- |
| Lock | Lock and unlock. Shows locked, unlocked, locking, unlocking and jammed. |
| Battery | Battery level in % (diagnostic). |

## How updates work

Home Assistant keeps one connection open to the Kevo cloud, which pushes a
message whenever a lock changes, whether it was turned by hand, by key, from
the Kevo app or from Home Assistant. Changes usually appear within about 10
seconds; the delay comes from the Kevo cloud and the gateway.

Each time the connection is made (at start-up and after any outage), the
current state of every lock is read before the entities become available, so
changes made while disconnected are picked up. While the connection is down,
the entities show as **unavailable** and it is retried with increasing delays
(up to 4 minutes).

## Examples

Lock the front door at 10 pm if it is unlocked:

```yaml
triggers:
  - trigger: time
    at: "22:00:00"
conditions:
  - condition: state
    entity_id: lock.front_door_lock
    state: unlocked
actions:
  - action: lock.lock
    target:
      entity_id: lock.front_door_lock
```

Get a notification when a lock jams:

```yaml
triggers:
  - trigger: state
    entity_id:
      - lock.front_door_lock
      - lock.back_door_lock
    to: jammed
actions:
  - action: notify.notify
    data:
      message: "{{ trigger.to_state.name }} is jammed"
```

Other ideas: lock every door when everyone has left, unlock for a trusted
arrival, or alert when a battery drops below 20%.

## Known limitations

- **Cloud only.** Control needs the Kevo cloud, the Kevo Plus gateway and your
  internet connection. There is no local control, and nothing works while any
  of those is down.
- **Admin eKeys.** Locks shared with you as a standard (non-admin) eKey can't
  be controlled and fail with an error.
- **No access history.** Who locked or unlocked a door, and eKey management,
  are not available; use the Kevo app for those.
- **Battery level** is whatever the lock reports to the Kevo cloud, which
  may change only in large steps.
- **Unofficial API.** Kevo has no public API; this integration uses the same
  cloud service as the mykevo.com web app, which Kwikset could change.

## Troubleshooting

- **Entities are unavailable:** check that the Kevo Plus gateway is online and
  that the locks respond in the Kevo app. The integration reconnects by
  itself.
- **Sign-in fails:** make sure you can sign in at mykevo.com with the same
  details. Use **Reconfigure** to change them.
- **Diagnostics:** Kevo Plus → ⋮ → **Download diagnostics** gives the
  connection and lock state with your email, password and lock IDs removed.
  Attach it to any issue you open.
- **Debug logging:** Kevo Plus → ⋮ → **Enable debug logging**, reproduce the
  problem, then disable it to download the log.

Report problems at
[github.com/AnthonyBe/home-assistant-kevo/issues](https://github.com/AnthonyBe/home-assistant-kevo/issues).

## Remove the integration

1. Go to **Settings → Devices & services → Kevo Plus**, open the ⋮ menu and
   choose **Delete**. This removes the locks' devices and entities from Home
   Assistant; nothing changes on the locks or in your Kevo account.
2. To remove the files too, uninstall **Kevo Plus** in the Marketplace and
   restart Home Assistant.

## Coming from dcmeglio/home-assistant-kevo

Both repositories install the `kevo_plus` domain, and the Marketplace allows
only one repository per domain and won't uninstall an integration that is
still configured. To switch:

1. Back up Home Assistant and have your mykevo.com details ready.
2. In the Marketplace, open the old repository, choose **Delete and
   uninstall**, and restart.
3. Install this repository from the Marketplace and restart again.
4. Set up Kevo Plus and select the same locks.

Home Assistant keeps removed devices and entities for 30 days and restores
them when the same locks are added again, so device IDs, entity IDs, areas,
names and history carry over. Other integrations attached to the lock devices,
such as Battery Notes, reconnect by themselves. Two names change from 1.x:
the lock entity is named after the device ("Front Door" rather than "Front
Door Lock"), and the battery sensor is named "Battery" and is diagnostic.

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

Tests use the official `pytest-homeassistant` package pinned to the oldest
supported Home Assistant release; CI also runs them against the newest release
including betas.
<!-- ha-marketplace:exclude-end -->
