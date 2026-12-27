"""Tests for setting lights one by one, against the simulated controller."""

from collections.abc import Generator
from typing import Any
from unittest.mock import patch

import probatio
import pytest

from homeassistant.auth.models import User
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.flux_led.const import DOMAIN
from custom_components.flux_led.drawing import (
    DRAWING_SCHEMA,
    LightRange,
    light_colors,
    light_ranges,
)

from .test_extended import (  # noqa: F401
    LIGHT,
    SPEED,
    FakeController,
    _on,
    controller,
    light,
)

OFF, RED, GREEN, BLUE = (0, 0, 0), (0, 100, 100), (60, 100, 100), (120, 100, 100)


@pytest.fixture(autouse=True)
def fast() -> Generator[None]:
    """Do not wait for the device."""
    path = "custom_components.flux_led.extended"
    with (
        patch(f"{path}._CONFIRM_DELAYS", (0, 0, 0)),
        patch(f"{path}._REPLY_TIMEOUT", 0.05),
    ):
        yield


async def _set(hass: HomeAssistant, *lights: dict[str, Any], **data: Any) -> None:
    await hass.services.async_call(
        DOMAIN,
        "set_lights",
        {"entity_id": LIGHT, "brightness": 255, "lights": list(lights), **data},
        blocking=True,
    )


def _attributes(hass: HomeAssistant) -> dict[str, Any]:
    return dict(hass.states.get(LIGHT).attributes)


@pytest.mark.usefixtures("light")
async def test_index_range_and_pattern(
    hass: HomeAssistant, controller: FakeController
) -> None:
    """Lights by number, range and pattern. The rest is off."""
    await _set(
        hass,
        {"lights": "1-6", "colors": ["red", "#00ff00", "off"]},
        {"lights": 6, "colors": [0, 0, 255]},
        {"lights": [155, "157"], "colors": "blue"},
    )
    assert controller.on
    assert controller.inits == 1
    assert controller.leds[:7] == [RED, GREEN, OFF, RED, GREEN, BLUE, OFF]
    assert controller.leds[7:154] == [OFF] * 147
    assert controller.leds[154:] == [BLUE, OFF, BLUE]
    assert len(controller.paints) == 4
    assert _attributes(hass)["effect"] == "Individual lights"


@pytest.mark.usefixtures("light")
async def test_keep_others(hass: HomeAssistant, controller: FakeController) -> None:
    """Other lights and the settings stay with keep_others."""
    await _set(hass, {"lights": "all", "colors": "red"}, effect="flowing", speed_pct=30)
    await _set(hass, {"lights": 2, "colors": "off"}, keep_others=True)
    assert controller.inits == 1
    assert controller.leds[:3] == [RED, OFF, RED]
    assert controller.paints[-1][2:6] == bytes((1, 1, 80, 30))
    await _set(hass, {"lights": 1, "colors": "blue"})
    assert controller.leds == [BLUE] + [OFF] * 156
    assert controller.paints[-1][2:6] == bytes((0, 1, 80, 100))


@pytest.mark.usefixtures("light")
async def test_keep_others_from_app(
    hass: HomeAssistant, controller: FakeController
) -> None:
    """Lights painted in the app are kept, but can't be dimmed from here."""
    await _on(hass)
    controller.leds = [GREEN] * 157
    controller.preset, controller.mode = 0x66, 0
    controller.protocol.data_received(controller.state())
    assert _attributes(hass)["effect"] == "Individual lights"
    await _set(hass, {"lights": 3, "colors": "red"}, keep_others=True)
    assert controller.inits == 0
    assert len(controller.paints) == 1
    assert controller.leds == [GREEN, GREEN, RED] + [GREEN] * 154
    with pytest.raises(HomeAssistantError, match="colors are not known"):
        await _on(hass, brightness=50)
    assert len(controller.paints) == 1
    assert not controller.colors


@pytest.mark.usefixtures("light")
async def test_keep_others_needs_a_drawing(
    hass: HomeAssistant, controller: FakeController
) -> None:
    """There is nothing to keep while an effect runs."""
    await _on(hass, effect="Christmas")
    with pytest.raises(ServiceValidationError, match="no other lights to keep"):
        await _set(hass, {"lights": 3, "colors": "red"}, keep_others=True)
    assert not controller.paints
    assert _attributes(hass)["effect"] == "Christmas"


@pytest.mark.usefixtures("light")
async def test_brightness_and_speed(
    hass: HomeAssistant, controller: FakeController
) -> None:
    """Both send the drawing again and do not add up."""
    await _set(hass, {"lights": "all", "colors": ["red", "blue"]}, effect="flowing")
    for _ in range(2):
        await _on(hass, brightness=128)
        assert controller.leds[:2] == [(0, 100, 50), (120, 100, 50)]
        assert _attributes(hass)["brightness"] == 128
    await hass.services.async_call(
        "number", "set_value", {"entity_id": SPEED, "value": 20}, blocking=True
    )
    assert controller.paints[-1][5] == 20
    assert controller.leds[:2] == [(0, 100, 50), (120, 100, 50)]
    assert hass.states.get(SPEED).state == "20"
    assert controller.inits == 1


@pytest.mark.usefixtures("light")
async def test_blink_and_effect(
    hass: HomeAssistant, controller: FakeController
) -> None:
    """Blinking is set for each group of lights, the effect for all."""
    await _set(
        hass,
        {"lights": "1-10", "colors": "red", "blink": "fast", "blink_speed": 40},
        {"lights": "11-157", "colors": "green"},
        effect="twinkling_stars",
        speed_pct=61,
        density=50,
        direction="right_to_left",
    )
    red, green = controller.paints
    assert red[2:7] == bytes((2, 2, 50, 61, 0x10))
    assert red[12] == 40
    assert green[2:7] == bytes((2, 2, 50, 61, 0))


@pytest.mark.usefixtures("light")
async def test_reported_as_static_fill(
    hass: HomeAssistant, controller: FakeController
) -> None:
    """A device may report the mode as the effect with the same number."""
    await _on(hass, effect="Christmas")
    controller.drawing_reply = (0x25, 0x66)
    await _set(hass, {"lights": 1, "colors": "red"})
    assert _attributes(hass)["effect"] == "Individual lights"
    await _on(hass, brightness=128)
    assert controller.leds[0] == (0, 100, 50)
    assert controller.inits == 1


@pytest.mark.usefixtures("light")
async def test_ignored(hass: HomeAssistant, controller: FakeController) -> None:
    """A device that ignores the lights gives an error, and still works after."""
    await _on(hass, effect="Christmas")
    controller.drawing_reply = None
    with pytest.raises(HomeAssistantError, match="did not switch.*0x25.*0x01"):
        await _set(hass, {"lights": 1, "colors": "red"})
    assert _attributes(hass)["effect"] == "Christmas"
    assert not controller.colors
    await _on(hass, rgb_color=[0, 0, 255], brightness=255)
    assert controller.hsv == bytes(BLUE)
    assert _attributes(hass)["effect"] is None
    await _on(hass, effect="Halloween")
    assert _attributes(hass)["effect"] == "Halloween"
    await _on(hass, brightness=100)
    assert _attributes(hass)["brightness"] == 100


@pytest.mark.usefixtures("light")
async def test_silent_device(hass: HomeAssistant, controller: FakeController) -> None:
    """A device that stops answering gives an error, and works once it answers."""
    await _on(hass)
    controller.quiet = True
    with pytest.raises(HomeAssistantError, match="did not answer"):
        await _set(hass, {"lights": 1, "colors": "red"})
    controller.quiet = False
    await _on(hass, rgb_color=[0, 0, 255], brightness=255)
    assert controller.hsv == bytes(BLUE)
    await _set(hass, {"lights": 1, "colors": "red"})
    assert controller.leds[0] == RED


@pytest.mark.usefixtures("light")
async def test_color_directly_before(
    hass: HomeAssistant, controller: FakeController
) -> None:
    """The library holds back state after a color. That is not a refusal."""
    await _on(hass, rgb_color=[0, 0, 255])
    await _set(hass, {"lights": 1, "colors": "red"})
    assert _attributes(hass)["effect"] == "Individual lights"
    await _on(hass, rgb_color=[0, 255, 0], brightness=255)
    assert _attributes(hass)["effect"] is None
    await _on(hass, brightness=128)
    assert controller.hsv == bytes((60, 100, 50))


@pytest.mark.usefixtures("light")
async def test_color_before_next_report(
    hass: HomeAssistant, controller: FakeController
) -> None:
    """A dim right after a color changes the color, not the drawing before it."""
    await _set(hass, {"lights": 1, "colors": "red"})
    sent = len(controller.paints)
    controller.quiet = True
    await _on(hass, rgb_color=[0, 255, 0], brightness=255)
    assert _attributes(hass)["effect"] is None
    await _on(hass, brightness=128)
    assert controller.hsv == bytes((60, 100, 50))
    assert len(controller.paints) == sent


@pytest.mark.usefixtures("light")
async def test_refused_before_sending(
    hass: HomeAssistant, controller: FakeController
) -> None:
    """Bad input sends nothing."""
    with pytest.raises(ServiceValidationError, match="outside 1-157"):
        await _set(hass, {"lights": "150-158", "colors": "red"})
    with pytest.raises(ServiceValidationError, match="at most 32"):
        await _set(hass, {"lights": "all", "colors": [[i, 0, 9] for i in range(33)]})
    assert not controller.on
    assert not controller.paints
    assert not controller.inits


async def test_designs(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    controller: FakeController,
    light: MockConfigEntry,
    hass_storage: dict[str, Any],
) -> None:
    """A design can be saved, listed, shown as an effect, reloaded and deleted."""
    client = await hass_ws_client(hass)

    async def _send(command: str, **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": f"flux_led/painter/{command}", "entity_id": LIGHT, **data}
        )
        return await client.receive_json()

    result = (await _send("get"))["result"]
    assert result["count"] == 157
    assert result["designs"] == {}
    assert result["current"] is None

    design = {"lights": [[255, 0, 0], None, [0, 0, 255, "slow", 50]]}
    assert (await _send("save", name=" Party ", design=design))["success"]
    assert _attributes(hass)["effect_list"][0] == "Party"
    assert not controller.paints
    for name in ("Christmas", "Wave", "Individual lights", " "):
        assert not (await _send("save", name=name, design=design))["success"]

    await _on(hass, effect="Party", brightness=255)
    assert controller.leds == [RED, OFF, BLUE] + [OFF] * 154
    assert _attributes(hass)["effect"] == "Party"
    result = (await _send("get"))["result"]
    assert result["current"]["lights"][:3] == design["lights"]
    assert len(result["current"]["lights"]) == 157

    await hass.config_entries.async_reload(light.entry_id)
    await hass.async_block_till_done()
    result = (await _send("get"))["result"]
    assert result["designs"]["Party"]["lights"] == design["lights"]
    assert _attributes(hass)["effect_list"][0] == "Party"

    assert (await _send("delete", name="Party"))["success"]
    assert "Party" not in _attributes(hass)["effect_list"]
    assert not (await _send("delete", name="Party"))["success"]

    key = f"{DOMAIN}.designs.{light.entry_id}"
    assert key in hass_storage
    await hass.config_entries.async_remove(light.entry_id)
    await hass.async_block_till_done()
    assert key not in hass_storage


@pytest.mark.usefixtures("light")
async def test_commands_need_control(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, hass_admin_user: User
) -> None:
    """A user who may not control the light can't use the commands."""
    client = await hass_ws_client(hass)
    hass_admin_user.groups = []
    for command in ("get", "save", "delete"):
        data = {"type": f"flux_led/painter/{command}", "entity_id": LIGHT}
        if command != "get":
            data["name"] = "x"
        if command == "save":
            data["design"] = {"lights": [None]}
        await client.send_json_auto_id(data)
        assert (await client.receive_json())["error"]["code"] == "unauthorized"


def test_ranges() -> None:
    """The forms a range can have."""
    assert light_ranges("1-10, 15,20-30/5") == [
        LightRange(1, 10),
        LightRange(15, 15),
        LightRange(20, 30, 5),
    ]
    assert light_ranges("all") == [LightRange(1, None)]
    assert list(LightRange(3, 1).indexes(10)) == [2, 1, 0]
    assert list(LightRange(1, 1).indexes(10)) == [0]
    assert list(LightRange(1, None, 4).indexes(10)) == [0, 4, 8]
    for bad in ("", "a", "1-", "1-5/0", True, 1.5, [], None):
        with pytest.raises(probatio.Invalid):
            light_ranges(bad)
    for outside in (LightRange(0, 3), LightRange(1, 11), LightRange(11, 1)):
        with pytest.raises(ServiceValidationError):
            outside.indexes(10)


def test_colors() -> None:
    """The forms a color can have. YAML turns a bare off into False."""
    assert light_colors([1, 2, 3]) == [(1, 2, 3)]
    assert light_colors([[1, 2, 3], "Red", "#0000FF"]) == [
        (1, 2, 3),
        (255, 0, 0),
        (0, 0, 255),
    ]
    assert light_colors(["off", False, None, [0, 0, 0]]) == [None] * 4
    assert light_colors(False) == [None]
    for bad in ([1, 2], [1, 2, 256], "nocolor", [], 7, True):
        with pytest.raises(probatio.Invalid):
            light_colors(bad)


def test_stored_drawing() -> None:
    """Bad stored lights are refused."""
    for bad in ([1, 2], [1, 2, 3, "slow"], [1, 2, 3, "no", 5], "red"):
        with pytest.raises(probatio.Invalid):
            DRAWING_SCHEMA({"lights": [bad]})
