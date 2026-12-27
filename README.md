# Magic Home (extended protocol) for Home Assistant

A patched copy of Home Assistant's built-in **Magic Home** (`flux_led`) integration. It adds support for newer controllers that the built-in one rejects with "Cannot determine protocol".

> **Remove this once Home Assistant ships the fix.** It replaces the built-in integration, so it also misses later core updates. Follow [lightinglibs/flux_led#555](https://github.com/lightinglibs/flux_led/pull/555).

## What it adds
- Controllers with an unknown model number that answer only with the extended status format. Made for module `AK001-ZJ21413` with model number `0x6E`, firmware 12. **0.10.0 is tested against a simulated controller.** On the real one, 0.9.0 loads and reads the state, and color, brightness and effects were tried with earlier builds of the library. Single lights have not been set on a real controller from here yet. While the vendor app was setting them, one was seen to report the mode that this package looks for.
- On and off, color, brightness, and 24 built-in effects with their speed.
- Holiday presets in the effect list: New Year, Valentine's Day, St. Patrick's Day, Independence Day, Halloween, Thanksgiving and Christmas. The colors and effects are our own choice, not copies of the vendor app's presets.
- The action `flux_led.set_extended_effect`: any built-in effect with one to eight colors of your own.
- The action `flux_led.set_lights`: a color for each light of the string.
- A dashboard card to paint the lights, and to save designs. Saved designs also appear in the effect list of the light.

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

## Single lights
### Card
Edit a dashboard, choose **Add card**, and look for **Magic Home painter**. There is no resource to add. If it is missing after an update, reload the page or restart the app.

Tap or drag to paint. On a touch screen, start a drag sideways; up and down scrolls the page. Nothing is sent until you press **Send to lights**. **Repeat pattern** repeats the lights from 1 to the last lit one along the string. Tap a saved design to show it. In YAML:

```yaml
type: custom:magic-home-painter
entity: light.example
```

### Action
```yaml
action: flux_led.set_lights
target:
  entity_id: light.example
data:
  brightness: 255
  lights:
    - lights: "1-50"          # repeats red, green, off
      colors: [red, green, "off"]
    - lights: "51-99/2, 120"  # every second light, and light 120
      colors: "#ff8000"
    - lights: 1
      colors: [0, 0, 255]
      blink: slow
```

- Lights are counted from 1. `all` means every light. Later items win.
- Lights that are not listed are turned off. With `keep_others: true` they stay as they are. That works only while the lights are already set one by one, from here or from the vendor app.
- `effect` moves the whole drawing: `static`, `flowing`, `twinkling_stars`, `twinkling_stars_2`, `stars_wink` or `accumulate`, with `speed_pct`, `density` and `direction`.
- A drawing can have up to 32 different colors, counting off. Each color is one command, and the limit keeps them from flooding the controller.
- After sending, the state of the controller is read. If it did not switch to single lights, the action fails with an error. This shows that the mode changed, not that every light has the right color.

## Limits
- The controller reports which effect is running, but not its colors. For an effect started in the vendor app, Home Assistant shows its name but can't change its speed or brightness. Select the effect again in Home Assistant first. The same applies after a restart.
- The same goes for a drawing made in the vendor app: `keep_others` works on it, but not speed or brightness, and the card can't show it. If you replace a drawing from Home Assistant with one from the app, Home Assistant can't tell, and a change of brightness brings the old one back.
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
| `custom_components/flux_led` | [home-assistant/core](https://github.com/home-assistant/core/tree/2026.12.3/homeassistant/components/flux_led) 2026.12.3 | Uses the bundled library. `extended.py`, `drawing.py`, `painter.py` and `www` are new; `__init__.py`, `light.py`, `number.py`, `coordinator.py`, `services.py` and the text, icon and manifest files are changed for them. |
| `custom_components/flux_led/lib` | [dccote/flux_led](https://github.com/dccote/flux_led/commit/84d0f8bb171251a4c6f56db73dd549cd907a5524) `84d0f8b`, a branch of [lightinglibs/flux_led](https://github.com/lightinglibs/flux_led) | `patches/0001-model-0x6e.patch`, and one import made relative. |
| `tests` | Home Assistant core 2026.12.3 | Import paths, and one timer marker. `test_extended.py` and `test_drawing.py` are new. |

The library is bundled so that it is fixed at one exact version and can't clash with the copy inside Home Assistant.

Thanks to the Home Assistant and `flux_led` authors, and to Daniel Côté and the other contributors to that branch for working out the extended protocol.

## License
Apache License 2.0 (`LICENSE`), as in Home Assistant. The bundled library in `custom_components/flux_led/lib` is LGPL 3.0 or later (`custom_components/flux_led/lib/LICENSE`).

## Tests
Run `pytest` in an environment with Home Assistant 2026.12.3 and the `pytest-homeassistant` package from the same tag of the core repository.
