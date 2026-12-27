# Magic Home (extended protocol) for Home Assistant

A patched copy of Home Assistant's built-in **Magic Home** (`flux_led`) integration. It adds support for newer controllers that the built-in one rejects with "Cannot determine protocol".

> **Remove this once Home Assistant ships the fix.** It replaces the built-in integration, so it also misses later core updates. Follow [lightinglibs/flux_led#555](https://github.com/lightinglibs/flux_led/pull/555).

## What it adds
- Controllers with an unknown model number that answer only with the extended status format. Made for module `AK001-ZJ21413` with model number `0x6E`, firmware 12. **0.9.0 is tested against a simulated controller.** On the real one, color, brightness and effects were tried with earlier builds of the library, not yet with this package.
- On and off, color, brightness, and 24 built-in effects with their speed.
- Holiday presets in the effect list: New Year, Valentine's Day, St. Patrick's Day, Independence Day, Halloween, Thanksgiving and Christmas. The colors and effects are our own choice, not copies of the vendor app's presets.
- The action `flux_led.set_extended_effect`: any built-in effect with one to eight colors of your own.

All other Magic Home devices use the same code as before, from the versions listed below.

```yaml
action: flux_led.set_extended_effect
target:
  entity_id: light.example
data:
  effect: Chase
  colors:
    - [255, 0, 0]
    - [0, 255, 0]
  speed_pct: 40
```

## Limits
- The controller reports which effect is running, but not its colors. For an effect started in the vendor app, Home Assistant shows its name but can't change its speed or brightness. Select the effect again in Home Assistant first. The same applies after a restart.
- A color sent while the light is off turns it on first, so the old color or effect may show briefly.
- `flux_led.set_custom_effect` is refused on these controllers. Use `set_extended_effect`.

## Install
Needs Home Assistant 2026.12 or later.

1. In HACS, open the menu, choose **Custom repositories**, and add this repository as an **Integration**.
2. Download it and restart Home Assistant.

It uses the same domain as the built-in integration, so existing devices keep their settings. To go back, remove it in HACS and restart.

## Sources
| Part | From | Changes |
| --- | --- | --- |
| `custom_components/flux_led` | [home-assistant/core](https://github.com/home-assistant/core/tree/2026.12.3/homeassistant/components/flux_led) 2026.12.3 | Uses the bundled library. `extended.py` is new; `light.py`, `number.py`, `coordinator.py`, `services.py` and the text, icon and manifest files are changed for it. |
| `custom_components/flux_led/lib` | [dccote/flux_led](https://github.com/dccote/flux_led/commit/84d0f8bb171251a4c6f56db73dd549cd907a5524) `84d0f8b`, a branch of [lightinglibs/flux_led](https://github.com/lightinglibs/flux_led) | `patches/0001-model-0x6e.patch`, and one import made relative. |
| `tests` | Home Assistant core 2026.12.3 | Import paths, and one timer marker. `test_extended.py` is new. |

The library is bundled so that it is fixed at one exact version and can't clash with the copy inside Home Assistant.

Thanks to the Home Assistant and `flux_led` authors, and to Daniel Côté and the other contributors to that branch for working out the extended protocol.

## License
Apache License 2.0 (`LICENSE`), as in Home Assistant. The bundled library in `custom_components/flux_led/lib` is LGPL 3.0 or later (`custom_components/flux_led/lib/LICENSE`).

## Tests
Run `pytest` in an environment with Home Assistant 2026.12.3 and the `pytest-homeassistant` package from the same tag of the core repository.
