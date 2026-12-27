"""Effects with a color list for devices that use the extended protocol.

Not part of the Home Assistant core integration.

These devices report the id and speed of the running effect, but not its
colors. This class remembers the effect it started last, so that a later speed
or brightness change can send the same colors again.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Final

from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .lib.aio import AIOWifiLedBulb
from .lib.pattern import (
    DEFAULT_EXTENDED_CUSTOM_EFFECT_COLORS,
    EXTENDED_CUSTOM_EFFECT_NAME_ID,
)

type RGB = tuple[int, int, int]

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


def _scale(color: RGB, brightness: int) -> RGB:
    """Dim a color. The device has no separate brightness for effects."""
    red, green, blue = color
    return (
        round(red * brightness / 255),
        round(green * brightness / 255),
        round(blue * brightness / 255),
    )


class ExtendedEffects:
    """Start effects on one device and remember the last one."""

    def __init__(self, device: AIOWifiLedBulb) -> None:
        """Initialize for a device that supports extended effects."""
        self._device = device
        self._last: ExtendedEffect | None = None

    @property
    def effect_list(self) -> list[str]:
        """Return the presets followed by the effects of the device."""
        return [*PRESETS, *self._device.effect_list]

    @property
    def current(self) -> ExtendedEffect | None:
        """Return the running effect if this class started it."""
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
        return self._device.effect

    async def async_start_named(self, name: str, brightness: int) -> None:
        """Start a preset, or an effect of the device with rainbow colors."""
        if not (effect := PRESETS.get(name)):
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

    async def async_start(self, effect: ExtendedEffect) -> None:
        """Send an effect to the device."""
        if not self._device.is_on:
            await self._device.async_turn_on()
        await self._device.async_set_extended_custom_effect(
            EXTENDED_CUSTOM_EFFECT_NAME_ID[effect.pattern],
            [_scale(color, effect.brightness) for color in effect.colors],
            speed=effect.speed,
            density=effect.density,
            direction=effect.direction,
            option=effect.option,
        )
        self._last = effect

    def _require_current(self) -> ExtendedEffect:
        """Return the running effect, or fail if its colors are not known."""
        if current := self.current:
            return current
        raise HomeAssistantError(
            "This effect was not started from Home Assistant, so its colors are not"
            " known. Select the effect again first"
        )
