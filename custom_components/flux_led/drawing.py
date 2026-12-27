"""Drawings: a color for each light of a string.

Not part of the Home Assistant core integration.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
import re
from typing import Any, Final, NamedTuple, Self

import probatio

from homeassistant.exceptions import ServiceValidationError
from homeassistant.util.color import color_name_to_rgb, rgb_hex_to_rgb_list

from .lib.const import ScribbleBlinkMode, ScribbleLED

type RGB = tuple[int, int, int]

INDIVIDUAL_LIGHTS: Final = "Individual lights"
# One command is sent for each different color. The limit keeps a drawing from
# flooding the controller. It is our own choice, not a known device limit.
MAX_COMMANDS: Final = 32

DRAWING_EFFECTS: Final = {
    "static": 0,
    "flowing": 1,
    "twinkling_stars": 2,
    "twinkling_stars_2": 3,
    "stars_wink": 5,
    "accumulate": 8,
}
DRAWING_DEFAULTS: Final = {
    "effect": "static",
    "speed": 100,
    "density": 80,
    "direction": 1,
}
BLINK_MODES: Final = {
    "none": ScribbleBlinkMode.NONE,
    "slow": ScribbleBlinkMode.SLOW,
    "fast": ScribbleBlinkMode.FAST,
}
DEFAULT_BLINK_SPEED: Final = 100

_RANGE: Final = re.compile(r"(\d{1,4})(?:\s*-\s*(\d{1,4})(?:\s*/\s*(\d{1,4}))?)?")


class Light(NamedTuple):
    """One light. No color means off."""

    rgb: RGB | None = None
    blink: str = "none"
    blink_speed: int = DEFAULT_BLINK_SPEED


OFF: Final = Light()


class LightRange(NamedTuple):
    """Lights from start to end, counted from 1. No end means the last light."""

    start: int
    end: int | None
    step: int = 1

    def indexes(self, count: int) -> range:
        """Return the zero-based indexes on a string of count lights."""
        end = count if self.end is None else self.end
        if not (1 <= self.start <= count and 1 <= end <= count):
            raise ServiceValidationError(
                f"Lights {self.start}-{end} are outside 1-{count}"
            )
        if end < self.start:
            return range(self.start - 1, end - 2, -self.step)
        return range(self.start - 1, end, self.step)


@dataclass(frozen=True, slots=True)
class Drawing:
    """A color for each light, and an optional effect over all of them.

    A light that is None was not set from here, so its color is not known.
    """

    lights: tuple[Light | None, ...]
    name: str = INDIVIDUAL_LIGHTS
    effect: str = DRAWING_DEFAULTS["effect"]
    speed: int = DRAWING_DEFAULTS["speed"]
    density: int = DRAWING_DEFAULTS["density"]
    direction: int = DRAWING_DEFAULTS["direction"]
    brightness: int = 255

    @property
    def complete(self) -> bool:
        """Return if every light is known."""
        return None not in self.lights

    def leds(self) -> list[ScribbleLED | None]:
        """Return the lights for the library, dimmed to the brightness."""
        return [
            None
            if light is None
            else ScribbleLED(
                rgb=scale(light.rgb, self.brightness) if light.rgb else None,
                blink_mode=BLINK_MODES[light.blink],
                blink_speed=light.blink_speed,
            )
            for light in self.lights
        ]

    def as_dict(self) -> dict[str, Any]:
        """Return the drawing as data for storage and the card."""
        return {
            "lights": [
                None
                if not light or not light.rgb
                else list(light.rgb)
                if light.blink == "none"
                else [*light.rgb, light.blink, light.blink_speed]
                for light in self.lights
            ],
            "effect": self.effect,
            "speed": self.speed,
            "density": self.density,
            "direction": self.direction,
        }

    @classmethod
    def from_dict(cls, name: str, data: dict[str, Any]) -> Self:
        """Create a drawing from data that passed DRAWING_SCHEMA."""
        return cls(
            name=name,
            lights=tuple(
                Light(tuple(light[:3]), *light[3:]) if light else OFF
                for light in data["lights"]
            ),
            **{key: data[key] for key in DRAWING_DEFAULTS},
        )

    def fit(self, count: int) -> tuple[Light | None, ...]:
        """Return the lights cut or filled with off to count lights."""
        return (*self.lights[:count], *[OFF] * (count - len(self.lights)))


def scale(color: RGB, brightness: int) -> RGB:
    """Dim a color. The device has no separate brightness for effects."""
    red, green, blue = color
    return (
        round(red * brightness / 255),
        round(green * brightness / 255),
        round(blue * brightness / 255),
    )


def paint(
    lights: Sequence[Light | None], items: Iterable[dict[str, Any]]
) -> tuple[Light | None, ...]:
    """Apply the items of the set_lights action in order."""
    result = list(lights)
    for item in items:
        indexes = [i for part in item["lights"] for i in part.indexes(len(result))]
        colors = item["colors"]
        for position, index in enumerate(indexes):
            result[index] = (
                Light(color, item["blink"], item["blink_speed"])
                if (color := colors[position % len(colors)])
                else OFF
            )
    return tuple(result)


def light_ranges(value: Any) -> list[LightRange]:
    """Validate lights: 5, "1-10", "1-99/2", "1-10, 15", "all", or a list."""
    if isinstance(value, list):
        if not value:
            raise probatio.Invalid("no lights given")
        return [part for item in value for part in light_ranges(item)]
    if isinstance(value, bool) or not isinstance(value, int | str):
        raise probatio.Invalid(f"not a light number or range: {value}")
    ranges = []
    for text in str(value).split(","):
        text = text.strip()
        if text.lower() == "all":
            ranges.append(LightRange(1, None))
            continue
        if not (match := _RANGE.fullmatch(text)):
            raise probatio.Invalid(f"not a light number or range: {text}")
        start, end, step = match.groups()
        if int(step or 1) < 1:
            raise probatio.Invalid(f"step must be at least 1: {text}")
        ranges.append(LightRange(int(start), int(end or start), int(step or 1)))
    return ranges


def _color(value: Any) -> RGB | None:
    """Validate a color: a name, #rrggbb, [r, g, b], or off."""
    # YAML reads a bare off as False
    if value is None or value is False:
        return None
    if isinstance(value, str):
        text = value.strip().lower()
        if text == "off":
            return None
        if re.fullmatch(r"#[0-9a-f]{6}", text):
            red, green, blue = rgb_hex_to_rgb_list(text[1:])
            return red, green, blue
        try:
            return tuple(color_name_to_rgb(text))
        except ValueError as err:
            raise probatio.Invalid(f"unknown color: {value}") from err
    if _is_rgb(value):
        return tuple(value) if any(value) else None
    raise probatio.Invalid(f"not a color: {value}")


def _is_rgb(value: Any) -> bool:
    """Return if value is three numbers from 0 to 255."""
    return (
        isinstance(value, list | tuple)
        and len(value) == 3
        and all(type(part) is int and 0 <= part <= 255 for part in value)
    )


def light_colors(value: Any) -> list[RGB | None]:
    """Validate one color, or a list of colors that is repeated."""
    if isinstance(value, list) and not _is_rgb(value):
        if not value:
            raise probatio.Invalid("no colors given")
        return [_color(item) for item in value]
    return [_color(value)]


def _stored_light(value: Any) -> list[Any] | None:
    """Validate a light of a stored drawing."""
    if value is None:
        return None
    if isinstance(value, list) and _is_rgb(value[:3]):
        blink = value[3:]
        if not blink or (
            len(blink) == 2
            and isinstance(blink[0], str)
            and blink[0] in BLINK_MODES
            and type(blink[1]) is int
            and 0 <= blink[1] <= 100
        ):
            return value if any(value[:3]) else None
    raise probatio.Invalid(f"not a light: {value}")


_PERCENT: Final = probatio.All(probatio.Coerce(int), probatio.Range(min=0, max=100))

LIGHTS_ITEM_SCHEMA: Final = probatio.Schema(
    {
        probatio.Required("lights"): light_ranges,
        probatio.Required("colors"): light_colors,
        probatio.Optional("blink", default="none"): probatio.In(list(BLINK_MODES)),
        probatio.Optional("blink_speed", default=DEFAULT_BLINK_SPEED): _PERCENT,
    }
)
DRAWING_SCHEMA: Final = probatio.Schema(
    {
        probatio.Required("lights"): probatio.All(
            [_stored_light], probatio.Length(min=1, max=255)
        ),
        probatio.Optional("effect", default="static"): probatio.In(
            list(DRAWING_EFFECTS)
        ),
        probatio.Optional("speed", default=DRAWING_DEFAULTS["speed"]): _PERCENT,
        probatio.Optional("density", default=DRAWING_DEFAULTS["density"]): _PERCENT,
        probatio.Optional(
            "direction", default=DRAWING_DEFAULTS["direction"]
        ): probatio.In([1, 2]),
    }
)
