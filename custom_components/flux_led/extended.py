"""Effects and drawings for devices that use the extended protocol.

Not part of the Home Assistant core integration.

These devices report the id and speed of the running effect, but not its
colors. This class remembers what it sent last, so that a later speed or
brightness change can send the same colors again.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from functools import partial
from typing import Any, Final

import probatio

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .const import DOMAIN, SIGNAL_STATE_UPDATED
from .drawing import (
    DRAWING_DEFAULTS,
    DRAWING_EFFECTS,
    DRAWING_SCHEMA,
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

_LOGGER = logging.getLogger(__name__)

type RGB = tuple[int, int, int]

STORAGE_VERSION: Final = 1
# What byte 7 of the state says while the lights are set one by one. After 0x25
# in byte 7, the same number in byte 8 is the effect Static Fill
_DRAWING_MODE: Final = 0x66
_CONFIRM_DELAYS: Final = (0.3, 0.7, 1.5)
_REPLY_TIMEOUT: Final = 3
_MAX_SILENT: Final = 2
# A state sent before the device started an effect can still arrive for a while
_EFFECT_SETTLE_TIME: Final = 5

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
        self._effect_sent = 0.0
        # What to send depends on what is shown, so both are done under the lock
        self._lock = asyncio.Lock()
        self._store_lock = asyncio.Lock()
        self._store = design_store(hass, entry_id)
        self.designs: dict[str, Drawing] = {}

    async def async_load(self) -> None:
        """Load the saved designs. One that can't be read is left out."""
        data = await self._store.async_load()
        for name, design in ((data or {}).get("designs") or {}).items():
            try:
                self.designs[name] = Drawing.from_dict(name, DRAWING_SCHEMA(design))
            except probatio.Invalid as err:
                _LOGGER.warning("Could not read the saved design %s: %s", name, err)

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
        return self._device.raw_state.preset_pattern == _DRAWING_MODE

    @callback
    def async_state_changed(self) -> None:
        """Forget an effect or a drawing once the device shows something else.

        Otherwise a later one from the app would be taken for it.
        """
        last = self._last
        if isinstance(last, Drawing):
            if not self.shows_drawing:
                self._last = None
        elif (
            last
            and self._device.effect != last.pattern
            and time.monotonic() > self._effect_sent + _EFFECT_SETTLE_TIME
        ):
            self._last = None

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
    def known(self) -> ExtendedEffect | Drawing | None:
        """Return what is shown now if all of its colors are known."""
        current = self.current
        if isinstance(current, Drawing) and not current.complete:
            return None
        return current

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

    async def async_start_named(
        self, name: str, get_brightness: Callable[[], int]
    ) -> None:
        """Start a design, a preset, or a device effect with rainbow colors."""

        def _effect() -> ExtendedEffect | Drawing:
            effect = self.designs.get(name) or PRESETS.get(name)
            if not effect and (known := self.known) and known.name == name:
                effect = known
            if not effect and name in EXTENDED_CUSTOM_EFFECT_NAME_ID:
                effect = ExtendedEffect(
                    name, name, tuple(DEFAULT_EXTENDED_CUSTOM_EFFECT_COLORS)
                )
            if not effect:
                raise ServiceValidationError(f"Unknown effect: {name}")
            return replace(effect, brightness=get_brightness())

        await self._async_start(_effect)

    async def async_start_custom(
        self,
        pattern: str,
        colors: Sequence[RGB],
        speed: int,
        density: int,
        direction: str,
        option: int,
        get_brightness: Callable[[], int],
    ) -> None:
        """Start an effect of the device with the given colors."""
        effect = partial(
            ExtendedEffect,
            name=pattern,
            pattern=pattern,
            colors=tuple(colors),
            speed=speed,
            density=density,
            direction=DIRECTIONS[direction],
            option=option,
        )
        await self._async_start(lambda: effect(brightness=get_brightness()))

    async def async_set_speed(self, speed: int) -> None:
        """Change the speed and keep the colors."""
        await self._async_start(lambda: replace(self._require_known(), speed=speed))

    async def async_set_brightness(self, brightness: int) -> None:
        """Change the brightness and keep the colors."""
        await self._async_start(
            lambda: (
                replace(self._require_known(), brightness=brightness)
                if self.effect
                else None
            ),
            lambda: self._device.async_set_brightness(brightness),
        )

    async def async_send_color(self, send: Callable[[], Awaitable[None]]) -> None:
        """Send something that ends the effect or drawing, such as a color."""
        await self._async_start(lambda: None, send)

    async def async_set_lights(
        self,
        items: Sequence[dict[str, Any]],
        keep_others: bool,
        get_brightness: Callable[[], int],
        settings: dict[str, Any],
    ) -> None:
        """Set lights one by one. Settings left out keep their value."""
        await self._async_start(
            lambda: self._painted(items, keep_others, get_brightness(), settings)
        )

    def _painted(
        self,
        items: Sequence[dict[str, Any]],
        keep_others: bool,
        brightness: int,
        settings: dict[str, Any],
    ) -> Drawing:
        """Return the drawing for the items of the set_lights action."""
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
        return Drawing(
            lights=paint(lights, items),
            brightness=brightness,
            **{**base, **settings},
        )

    async def async_save_design(self, name: str, data: dict[str, Any]) -> None:
        """Save a design under a name, over an older one with that name."""
        if name in self._reserved_names:
            raise ServiceValidationError(f"{name} is the name of an effect")
        design = Drawing.from_dict(name, data)
        _check_commands(design)
        async with self._store_lock:
            await self._async_store({**self.designs, name: design})

    async def async_delete_design(self, name: str) -> None:
        """Delete a design."""
        async with self._store_lock:
            if name not in self.designs:
                raise ServiceValidationError(f"There is no design named {name}")
            await self._async_store(
                {k: v for k, v in self.designs.items() if k != name}
            )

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

    async def _async_start(
        self,
        get_effect: Callable[[], ExtendedEffect | Drawing | None],
        send_other: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        """Send an effect or a drawing, or something else if there is none.

        The effect is worked out once earlier changes are done, because they
        change what is shown.
        """
        async with self._lock:
            try:
                effect = get_effect()
                if isinstance(effect, Drawing):
                    await self._async_draw(effect)
                elif effect:
                    await self._async_start_effect(effect)
                elif send_other:
                    # Forgotten last, because the brightness may be taken from it
                    try:
                        await send_other()
                    finally:
                        self._last = None
            finally:
                self._update_entities()

    async def _async_draw(self, drawing: Drawing) -> None:
        """Send a drawing and make sure that the device took it.

        The device does not answer a command, so its state is read afterwards.
        """
        drawing = replace(drawing, lights=drawing.fit(self._require_light_count()))
        _check_commands(drawing)
        await self._async_ensure_on()
        enter_mode = not self.shows_drawing
        if not enter_mode:
            # From here on, some of the lights may have changed. An effect needs
            # no such care: its mode is compared before it is used
            self._last = None
        await self._device.async_set_scribble(
            drawing.leds(),
            effect=DRAWING_EFFECTS[drawing.effect],
            direction=drawing.direction,
            density=drawing.density,
            speed=drawing.speed,
            enter_mode=enter_mode,
        )
        state = None
        silent = 0
        for delay in _CONFIRM_DELAYS:
            await asyncio.sleep(delay)
            reply = await self._device.async_request_extended_state(_REPLY_TIMEOUT)
            state = reply or state
            silent += not reply
            if silent == _MAX_SILENT:
                break
            if reply and reply[7] == _DRAWING_MODE:
                self._device.set_reported_mode(reply[7], reply[8])
                self._last = drawing
                return
        if state is None:
            raise HomeAssistantError(
                "The controller did not answer after the lights were sent"
            )
        raise HomeAssistantError(
            "The controller did not switch to individual lights, so it may not show"
            f" them (it reports mode {state[7]:#04x}, effect {state[8]:#04x})."
            " Colors and effects still work"
        )

    async def _async_ensure_on(self) -> None:
        """Turn the lights on, or fail."""
        if not self._device.is_on and not await self._device.async_turn_on():
            raise HomeAssistantError("The lights did not turn on")

    async def _async_start_effect(self, effect: ExtendedEffect) -> None:
        """Send an effect to the device."""
        await self._async_ensure_on()
        await self._device.async_set_extended_custom_effect(
            EXTENDED_CUSTOM_EFFECT_NAME_ID[effect.pattern],
            [scale(color, effect.brightness) for color in effect.colors],
            speed=effect.speed,
            density=effect.density,
            direction=effect.direction,
            option=effect.option,
        )
        self._last = effect
        self._effect_sent = time.monotonic()

    def _require_known(self) -> ExtendedEffect | Drawing:
        """Return what is shown now, or fail if its colors are not known."""
        if known := self.known:
            return known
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
