"""End-to-end tests against a simulated controller with model number 0x6E.

The simulated device behaves as the real one was seen to: it reports the id and
speed of an effect but never its colors, and keeps the old color in its state.
"""

import asyncio
from collections.abc import Generator
from unittest.mock import patch

import pytest

from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pytest_homeassistant.common import MockConfigEntry

from custom_components.flux_led.const import DOMAIN
from custom_components.flux_led.extended import PRESETS
from custom_components.flux_led.lib.pattern import EXTENDED_CUSTOM_EFFECT_NAME_ID

from . import IP_ADDRESS, MAC_ADDRESS, _patch_discovery

LIGHT = "light.lights"
SPEED = "number.lights_effect_speed"


class FakeController(asyncio.Transport):
    """A controller that only answers with the extended state."""

    def __init__(self) -> None:
        """Start switched off with an effect selected."""
        super().__init__()
        self.on, self.mode, self.speed = False, 0x66, 0x50
        self.hsv = bytes((0, 0, 0))
        self.effects: list[bytes] = []
        self.colors: list[bytes] = []
        self.quiet = False
        # Lights set one by one: what the device does, and what it shows
        self.preset, self.drawing_reply = 0x25, (0x66, 0x01)
        self.inits = 0
        self.paints: list[bytes] = []
        self.leds: list[tuple[int, ...] | None] = [None] * 157
        self.protocol: asyncio.Protocol

    def write(self, data: bytes) -> None:
        """Handle one command."""
        data = bytes(data)
        inner = data[10:-1] if data[:4] == b"\xb0\xb1\xb2\xb3" else data
        if inner[:2] == b"\x71\x23":
            self.on = True
        elif inner[:2] == b"\x71\x24":
            self.on = False
        elif inner[:2] == b"\xe0\x01":
            self.colors.append(inner)
            self.preset, self.mode, self.hsv = 0x25, 0x6E, inner[4:7]
        elif inner[:2] == b"\xe1\x21":
            self.effects.append(inner)
            self.preset, self.mode, self.speed = 0x25, inner[4], inner[8]
        elif inner[:2] in (b"\xe1\x23", b"\xe1\x26"):
            self._scribble(inner)
        elif inner[:1] != b"\x81":
            return
        if self.quiet:
            return
        asyncio.get_running_loop().call_soon(self.protocol.data_received, self.state())

    def _scribble(self, inner: bytes) -> None:
        """Handle the commands for single lights."""
        if self.drawing_reply is None:
            return
        self.preset, self.mode = self.drawing_reply
        if inner[1] == 0x23:
            assert inner[8] == 157
            assert len(inner) == 9 + 157 * 7
            self.inits += 1
            return
        self.paints.append(inner)
        assert len(inner) == 13 + 20
        for index in range(157):
            if inner[13 + index // 8] & (0x80 >> index % 8):
                self.leds[index] = tuple(inner[7:10])

    def state(self) -> bytes:
        """Return the state reply."""
        return (
            b"\xea\x81\x01\x00\x6e\x0c"
            + bytes(
                (0x23 if self.on else 0x24, self.preset, self.mode, self.speed, 0xF0)
            )
            + self.hsv
            + b"\xff\x00\x05\x00\x9d\xff\xff\xff\xff\x01\x00\x00\x03"
        )

    def write_eof(self) -> None:
        """Finish writing."""

    def close(self) -> None:
        """Close."""

    def is_closing(self) -> bool:
        """Return if closing."""
        return False

    def get_extra_info(self, name: str, default: object = None) -> object:
        """Return the peer."""
        return (IP_ADDRESS, 5577) if name == "peername" else default


@pytest.fixture
def controller() -> Generator[FakeController]:
    """Connect the library to a simulated controller."""
    device = FakeController()

    connect = asyncio.base_events.BaseEventLoop.create_connection

    async def _connect(self, factory, *args, **kwargs):
        if IP_ADDRESS not in args:
            return await connect(self, factory, *args, **kwargs)
        device.protocol = factory()
        device.protocol.connection_made(device)
        return device, device.protocol

    with patch("asyncio.base_events.BaseEventLoop.create_connection", _connect):
        yield device


@pytest.fixture
async def light(hass: HomeAssistant, controller: FakeController) -> MockConfigEntry:
    """Set up the integration."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_HOST: IP_ADDRESS},
        title="Lights",
        unique_id=MAC_ADDRESS,
    )
    entry.add_to_hass(hass)
    with _patch_discovery(no_device=True):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        yield entry
        if hass.config_entries.async_get_entry(entry.entry_id):
            await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def _on(hass: HomeAssistant, **data: object) -> None:
    await hass.services.async_call(
        LIGHT_DOMAIN, "turn_on", {"entity_id": LIGHT, **data}, blocking=True
    )
    await asyncio.sleep(0)


def _colors(command: bytes) -> list[tuple[int, int, int]]:
    """Return the (hue / 2, saturation, value) list of an effect command."""
    assert command[15] == (len(command) - 16) / 5
    return [tuple(command[i : i + 3]) for i in range(16, len(command), 5)]


@pytest.mark.usefixtures("light")
async def test_setup(hass: HomeAssistant) -> None:
    """The device sets up as an RGB light with presets."""
    state = hass.states.get(LIGHT)
    assert state.state == "off"
    assert state.attributes["supported_color_modes"] == ["rgb"]
    assert state.attributes["effect_list"][: len(PRESETS)] == list(PRESETS)
    assert "Collision" in state.attributes["effect_list"]


@pytest.mark.usefixtures("light")
async def test_color(hass: HomeAssistant, controller: FakeController) -> None:
    """A color turns the light on and is not reported as an effect."""
    await _on(hass, effect="Christmas")
    await _on(hass, rgb_color=[0, 0, 255], brightness=128)
    assert controller.on
    assert controller.hsv == bytes((120, 100, 50))
    state = hass.states.get(LIGHT)
    assert state.attributes["effect"] is None
    assert state.attributes["rgb_color"] == (0, 0, 255)
    assert state.attributes["brightness"] in (127, 128)


@pytest.mark.usefixtures("light")
async def test_color_turns_on(hass: HomeAssistant, controller: FakeController) -> None:
    """A color sent while the light is off turns it on first."""
    await _on(hass, rgb_color=[255, 0, 0])
    assert controller.on
    assert hass.states.get(LIGHT).state == "on"


@pytest.mark.usefixtures("light")
async def test_preset_keeps_colors(
    hass: HomeAssistant, controller: FakeController
) -> None:
    """Brightness and speed changes keep the colors of the preset."""
    await _on(hass, effect="Christmas", brightness=255)
    assert controller.on
    assert _colors(controller.effects[-1]) == [(0, 100, 100), (60, 100, 100)]
    assert hass.states.get(LIGHT).attributes["effect"] == "Christmas"

    await _on(hass, brightness=128)
    assert _colors(controller.effects[-1]) == [(0, 100, 50), (60, 100, 50)]
    state = hass.states.get(LIGHT)
    assert state.attributes["effect"] == "Christmas"
    assert state.attributes["brightness"] == 128

    await hass.services.async_call(
        "number", "set_value", {"entity_id": SPEED, "value": 77}, blocking=True
    )
    assert controller.effects[-1][8] == 77
    assert _colors(controller.effects[-1]) == [(0, 100, 50), (60, 100, 50)]
    assert hass.states.get(LIGHT).attributes["effect"] == "Christmas"


@pytest.mark.usefixtures("light")
async def test_changes_before_next_report(
    hass: HomeAssistant, controller: FakeController
) -> None:
    """Changes made before the device reports back are handled in order."""
    await _on(hass)
    controller.quiet = True
    await _on(hass, effect="Halloween", brightness=255)
    assert hass.states.get(LIGHT).attributes["effect"] == "Halloween"
    await _on(hass, brightness=128)
    assert [color[2] for color in _colors(controller.effects[-1])] == [50, 50]
    await _on(hass, rgb_color=[0, 255, 0], brightness=255)
    assert hass.states.get(LIGHT).attributes["effect"] is None
    await _on(hass, brightness=128)
    assert controller.hsv == bytes((60, 100, 50))


@pytest.mark.usefixtures("light")
@pytest.mark.parametrize("name", list(PRESETS))
async def test_presets(
    hass: HomeAssistant, controller: FakeController, name: str
) -> None:
    """Every preset is accepted by the library."""
    await _on(hass, effect=name)
    command = controller.effects[-1]
    assert command[4] == EXTENDED_CUSTOM_EFFECT_NAME_ID[PRESETS[name].pattern]
    assert command[8] == PRESETS[name].speed
    assert len(_colors(command)) == len(PRESETS[name].colors)


@pytest.mark.usefixtures("light")
async def test_action(hass: HomeAssistant, controller: FakeController) -> None:
    """The action sends every setting."""
    data = {
        "entity_id": LIGHT,
        "effect": "Collision",
        "colors": [[255, 0, 0], [0, 255, 0], [0, 0, 255]],
        "speed_pct": 40,
        "density": 70,
        "direction": "right_to_left",
        "option": 1,
        "brightness": 255,
    }
    await hass.services.async_call(DOMAIN, "set_extended_effect", data, blocking=True)
    command = controller.effects[-1]
    assert command[4:9] == bytes((0x0F, 1, 2, 70, 40))
    assert _colors(command) == [(0, 100, 100), (60, 100, 100), (120, 100, 100)]
    assert hass.states.get(LIGHT).attributes["effect"] == "Collision"


@pytest.mark.usefixtures("light")
async def test_effect_from_app(hass: HomeAssistant, controller: FakeController) -> None:
    """An effect started elsewhere is shown and is never overwritten by a dim."""
    await _on(hass, effect="New Year")
    controller.speed = 41
    controller.protocol.data_received(controller.state())
    assert hass.states.get(LIGHT).attributes["effect"] == "Collision"
    sent = len(controller.effects)
    with pytest.raises(HomeAssistantError, match="not started from Home Assistant"):
        await _on(hass, brightness=50)
    assert len(controller.effects) == sent
    assert not controller.colors


@pytest.mark.usefixtures("light")
async def test_set_custom_effect_refused(hass: HomeAssistant) -> None:
    """The core action is refused, as the device ignores its command."""
    with pytest.raises(ServiceValidationError, match="set_extended_effect"):
        await hass.services.async_call(
            DOMAIN,
            "set_custom_effect",
            {"entity_id": LIGHT, "colors": [[255, 0, 0]]},
            blocking=True,
        )
