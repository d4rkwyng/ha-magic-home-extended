"""Effects and drawings for devices that use the extended protocol.

Not part of the Home Assistant core integration.

These devices report the id and speed of the running effect, but not its
colors. This class remembers what it sent last, so that a later speed or
brightness change can send the same colors again.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, Final

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .const import DOMAIN, SIGNAL_STATE_UPDATED
from .drawing import (
    DRAWING_DEFAULTS,
    DRAWING_EFFECTS,
    INDIVIDUAL_LIGHTS,
    MAX_COMMANDS,
    OFF,
    Drawing,
    paint,
    scale,
)
from .lib.aio import AIOWifiLedBulb
from .lib.pattern import (
    DEFAULT_EXTENDED_CUSTOM_EFFECT_COLORS,
    EXTENDED_CUSTOM_EFFECT_NAME_ID,
)

type RGB = tuple[int, int, int]

STORAGE_VERSION: Final = 1
# What byte 7 of the state says while the lights are set one by one
_DRAWING_MODE: Final = 0x66
# The same number as an effect id (Static Fill), after 0x25 in byte 7
_EFFECT_MODE: Final = 0x25
_CONFIRM_DELAYS: Final = (0.3, 0.7, 1.5)
_REPLY_TIMEOUT: Final = 3

MAX_COLORS: Final = 8
DEFAULT_SPEED: Final = 50
DEFAULT_DENSITY: Final = 50
DIRECTIONS: Final = {"left_to_right": 1, "right_to_left": 2}


@dataclass(frozen=True, slots=True)
class ExtendedEffect:
    """An effect and everything needed to send it again."""

    name: str
    pattern: str
    colors: tuple[RGB, ...]
    speed: int = DEFAULT_SPEED
    density: int = DEFAULT_DENSITY
    direction: int = DIRECTIONS["left_to_right"]
    option: int = 0
    brightness: int = 255


_RED: Final = (255, 0, 0)
_GREEN: Final = (0, 255, 0)
_BLUE: Final = (0, 0, 255)
_WHITE: Final = (255, 255, 255)
_ORANGE: Final = (255, 80, 0)
_PURPLE: Final = (128, 0, 255)
_GOLD: Final = (255, 160, 0)
_PINK: Final = (255, 40, 120)

PRESETS: Final = {
    effect.name: effect
    for effect in (
        ExtendedEffect("New Year", "Collision", (_GOLD, _WHITE, _BLUE), 40),
        ExtendedEffect("Valentine's Day", "Breathe", (_RED, _PINK), 40),
        ExtendedEffect("St. Patrick's Day", "Wave", (_GREEN, _WHITE), 40),
        ExtendedEffect("Independence Day", "Fireworks", (_RED, _WHITE, _BLUE), 50),
        ExtendedEffect("Halloween", "Wave", (_ORANGE, _PURPLE), 40),
        ExtendedEffect("Thanksgiving", "Wave", (_ORANGE, _GOLD, _RED), 30),
        ExtendedEffect("Christmas", "Wave", (_RED, _GREEN), 40),
    )
}


class ExtendedEffects:
    """Start effects and drawings on one device and remember the last one."""

    def __init__(
        self, hass: HomeAssistant, device: AIOWifiLedBulb, entry_id: str
    ) -> None:
        """Initialize for a device that supports extended effects."""
        self._hass = hass
        self._device = device
        self._last: ExtendedEffect | Drawing | None = None
        self._confirmed: tuple[int, int] | None = None
        self._lock = asyncio.Lock()
        self._store = design_store(hass, entry_id)
        self.designs: dict[str, Drawing] = {}

    async def async_load(self) -> None:
        """Load the saved designs."""
        if data := await self._store.async_load():
            self.designs = {
                name: Drawing.from_dict(name, design)
                for name, design in data["designs"].items()
            }

    @property
    def effect_list(self) -> list[str]:
        """Return the designs, the presets and the effects of the device."""
        return [*self.designs, *PRESETS, *self._device.effect_list]

    @property
    def light_count(self) -> int:
        """Return the number of lights set in the controller."""
        return self._device.led_count or 0

    @property
    def shows_drawing(self) -> bool:
        """Return if the device says that its lights are set one by one."""
        report = self._report
        return report[0] == _DRAWING_MODE or (
            isinstance(self._last, Drawing) and report == self._confirmed
        )

    @property
    def _report(self) -> tuple[int, int]:
        """Return the mode and the effect id that the device reported."""
        state = self._device.raw_state
        return (state.preset_pattern, state.mode)

    @property
    def current(self) -> ExtendedEffect | Drawing | None:
        """Return what is shown now if this class started it."""
        if isinstance(self._last, Drawing):
            return self._last if self.shows_drawing else None
        if (
            (last := self._last)
            and self._device.effect == last.pattern
            and self._device.speed == last.speed
        ):
            return last
        return None

    @property
    def effect(self) -> str | None:
        """Return the name of the running effect."""
        if current := self.current:
            return current.name
        if self.shows_drawing:
            return INDIVIDUAL_LIGHTS
        return self._device.effect

    @property
    def speed(self) -> int:
        """Return the speed of what is shown now."""
        return current.speed if (current := self.current) else self._device.speed

    async def async_start_named(self, name: str, brightness: int) -> None:
        """Start a design, a preset, or a device effect with rainbow colors."""
        effect: ExtendedEffect | Drawing | None
        if not (effect := self.designs.get(name) or PRESETS.get(name)):
            current = self.current
            if current and current.name == name:
                effect = current
            elif name in EXTENDED_CUSTOM_EFFECT_NAME_ID:
                effect = ExtendedEffect(
                    name, name, tuple(DEFAULT_EXTENDED_CUSTOM_EFFECT_COLORS)
                )
            else:
                raise ServiceValidationError(f"Unknown effect: {name}")
        await self.async_start(replace(effect, brightness=brightness))

    async def async_start_custom(
        self,
        pattern: str,
        colors: Sequence[RGB],
        speed: int,
        density: int,
        direction: str,
        option: int,
        brightness: int,
    ) -> None:
        """Start an effect of the device with the given colors."""
        await self.async_start(
            ExtendedEffect(
                name=pattern,
                pattern=pattern,
                colors=tuple(colors),
                speed=speed,
                density=density,
                direction=DIRECTIONS[direction],
                option=option,
                brightness=brightness,
            )
        )

    async def async_set_speed(self, speed: int) -> None:
        """Change the speed and keep the colors."""
        await self.async_start(replace(self._require_current(), speed=speed))

    async def async_set_brightness(self, brightness: int) -> None:
        """Change the brightness and keep the colors."""
        await self.async_start(replace(self._require_current(), brightness=brightness))

    async def async_set_lights(
        self,
        items: Sequence[dict[str, Any]],
        keep_others: bool,
        brightness: int,
        settings: dict[str, Any],
    ) -> None:
        """Set lights one by one. Settings left out keep their value."""
        count = self._require_light_count()
        current = self.current
        lights: Sequence[Any] = [OFF] * count
        if not keep_others:
            current = None
        elif not self.shows_drawing:
            raise ServiceValidationError(
                "There are no other lights to keep: the lights are not set one by one"
                " now. Leave out keep_others"
            )
        else:
            # Lights set in the app keep their color, but it is not known here
            lights = current.fit(count) if current else [None] * count
        base = (
            {key: getattr(current, key) for key in DRAWING_DEFAULTS}
            if current
            else DRAWING_DEFAULTS
        )
        await self.async_start(
            Drawing(
                lights=paint(lights, items),
                brightness=brightness,
                **{**base, **settings},
            )
        )

    async def async_save_design(self, name: str, data: dict[str, Any]) -> None:
        """Save a design under a name, over an older one with that name."""
        if name in self._reserved_names:
            raise ServiceValidationError(f"{name} is the name of an effect")
        design = Drawing.from_dict(name, data)
        _check_commands(design)
        await self._async_store({**self.designs, name: design})

    async def async_delete_design(self, name: str) -> None:
        """Delete a design."""
        if name not in self.designs:
            raise ServiceValidationError(f"There is no design named {name}")
        await self._async_store({k: v for k, v in self.designs.items() if k != name})

    async def _async_store(self, designs: dict[str, Drawing]) -> None:
        """Write the designs, and use them once that worked."""
        await self._store.async_save(
            {"designs": {name: design.as_dict() for name, design in designs.items()}}
        )
        self.designs = designs
        self._update_entities()

    @property
    def _reserved_names(self) -> set[str]:
        """Return the names a design can't have."""
        return {INDIVIDUAL_LIGHTS, "off", *PRESETS, *self._device.effect_list}

    def _update_entities(self) -> None:
        """Write the state of all entities of the device."""
        async_dispatcher_send(
            self._hass, SIGNAL_STATE_UPDATED.format(self._device.ipaddr)
        )

    def _require_light_count(self) -> int:
        """Return the number of lights, or fail if the device has not said."""
        if count := self.light_count:
            return count
        raise HomeAssistantError("The controller did not report how many lights it has")

    async def async_start(self, effect: ExtendedEffect | Drawing) -> None:
        """Send an effect or a drawing to the device."""
        async with self._lock:
            try:
                if isinstance(effect, Drawing):
                    await self._async_draw(effect)
                else:
                    await self._async_start_effect(effect)
            finally:
                self._update_entities()

    async def _async_draw(self, drawing: Drawing) -> None:
        """Send a drawing and make sure that the device took it.

        The device does not answer a command, so its state is read afterwards.
        """
        drawing = replace(drawing, lights=drawing.fit(self._require_light_count()))
        _check_commands(drawing)
        before, last = self._report, self._last
        enter_mode = not self.shows_drawing
        if not self._device.is_on:
            await self._device.async_turn_on()
        await self._device.async_set_scribble(
            drawing.leds(),
            effect=DRAWING_EFFECTS[drawing.effect],
            direction=drawing.direction,
            density=drawing.density,
            speed=drawing.speed,
            enter_mode=enter_mode,
        )
        # Until the device confirms it, it is not known what it shows
        self._last = None if enter_mode else drawing
        report = None
        for delay in _CONFIRM_DELAYS:
            await asyncio.sleep(delay)
            if not (
                state := await self._device.async_request_extended_state(_REPLY_TIMEOUT)
            ):
                continue
            report = (state[7], state[8] if state[7] == _EFFECT_MODE else 0)
            if report[0] == _DRAWING_MODE or (
                report == (_EFFECT_MODE, _DRAWING_MODE)
                and (not enter_mode or report != before)
            ):
                self._device.set_reported_mode(*report)
                self._confirmed = report
                self._last = drawing
                return
        # An effect may still be running. Its mode is compared before it is used
        self._last = last if enter_mode else None
        if report is None:
            raise HomeAssistantError(
                "The controller did not answer after the lights were sent"
            )
        raise HomeAssistantError(
            "The controller did not switch to individual lights, so it may not show"
            f" them (it reports mode {report[0]:#04x}, effect {report[1]:#04x})."
            " Colors and effects still work"
        )

    async def _async_start_effect(self, effect: ExtendedEffect) -> None:
        """Send an effect to the device."""
        if not self._device.is_on:
            await self._device.async_turn_on()
        await self._device.async_set_extended_custom_effect(
            EXTENDED_CUSTOM_EFFECT_NAME_ID[effect.pattern],
            [scale(color, effect.brightness) for color in effect.colors],
            speed=effect.speed,
            density=effect.density,
            direction=effect.direction,
            option=effect.option,
        )
        self._last = effect

    def _require_current(self) -> ExtendedEffect | Drawing:
        """Return what is shown now, or fail if its colors are not known."""
        current = self.current
        if current and (not isinstance(current, Drawing) or current.complete):
            return current
        raise HomeAssistantError(
            "This was not started from Home Assistant, so its colors are not known."
            " Select the effect or design again first"
        )


def design_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the storage for the designs of one device."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.designs.{entry_id}")


def _check_commands(drawing: Drawing) -> None:
    """Fail if a drawing needs too many commands."""
    if len({light or OFF for light in drawing.lights}) > MAX_COMMANDS:
        raise ServiceValidationError(
            f"A drawing can have at most {MAX_COMMANDS} different colors"
        )
