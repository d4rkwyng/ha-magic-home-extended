"""Services for the Magic Home integration."""

from enum import StrEnum

from .lib.const import MultiColorEffects
import probatio

from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, service
from homeassistant.helpers.typing import VolDictType

from .const import DOMAIN, TRANSITION_GRADUAL, TRANSITION_JUMP, TRANSITION_STROBE
from .drawing import DRAWING_EFFECTS, LIGHTS_ITEM_SCHEMA
from .extended import DEFAULT_DENSITY, DEFAULT_SPEED, DIRECTIONS, MAX_COLORS
from .lib.pattern import EXTENDED_CUSTOM_EFFECT_NAME_ID


class FluxLedService(StrEnum):
    """Store keys for Magic Home services."""

    SET_CUSTOM_EFFECT = "set_custom_effect"
    SET_EXTENDED_EFFECT = "set_extended_effect"
    SET_LIGHTS = "set_lights"
    SET_ZONES = "set_zones"
    SET_MUSIC_MODE = "set_music_mode"


class FluxLedServiceArgument(StrEnum):
    """Store keys for Magic Home service arguments."""

    COLORS = "colors"
    SPEED_PCT = "speed_pct"
    TRANSITION = "transition"
    DENSITY = "density"
    DIRECTION = "direction"
    OPTION = "option"
    EFFECT = "effect"
    LIGHTS = "lights"
    KEEP_OTHERS = "keep_others"
    SENSITIVITY = "sensitivity"
    BRIGHTNESS = "brightness"
    LIGHT_SCREEN = "light_screen"
    FOREGROUND_COLOR = "foreground_color"
    BACKGROUND_COLOR = "background_color"


CUSTOM_EFFECT_DICT: VolDictType = {
    probatio.Required(FluxLedServiceArgument.COLORS): probatio.All(
        probatio.EnsureList(),
        probatio.Length(min=1, max=16),
        [
            probatio.All(
                probatio.Coerce(tuple),
                probatio.ExactSequence((cv.byte, cv.byte, cv.byte)),
            )
        ],
    ),
    probatio.Optional(FluxLedServiceArgument.SPEED_PCT, default=50): probatio.All(
        probatio.Coerce(int), probatio.Percentage()
    ),
    probatio.Optional(
        FluxLedServiceArgument.TRANSITION, default=TRANSITION_GRADUAL
    ): probatio.All(
        cv.string, probatio.In([TRANSITION_GRADUAL, TRANSITION_JUMP, TRANSITION_STROBE])
    ),
}
SET_EXTENDED_EFFECT_DICT: VolDictType = {
    probatio.Required(FluxLedServiceArgument.EFFECT): probatio.In(
        list(EXTENDED_CUSTOM_EFFECT_NAME_ID)
    ),
    probatio.Required(FluxLedServiceArgument.COLORS): probatio.All(
        probatio.EnsureList(),
        probatio.Length(min=1, max=MAX_COLORS),
        [
            probatio.All(
                probatio.Coerce(tuple),
                probatio.ExactSequence((cv.byte, cv.byte, cv.byte)),
            )
        ],
    ),
    probatio.Optional(
        FluxLedServiceArgument.SPEED_PCT, default=DEFAULT_SPEED
    ): probatio.All(probatio.Coerce(int), probatio.Range(min=0, max=100)),
    probatio.Optional(
        FluxLedServiceArgument.DENSITY, default=DEFAULT_DENSITY
    ): probatio.All(probatio.Coerce(int), probatio.Range(min=0, max=100)),
    probatio.Optional(
        FluxLedServiceArgument.DIRECTION, default="left_to_right"
    ): probatio.In(list(DIRECTIONS)),
    probatio.Optional(FluxLedServiceArgument.OPTION, default=0): probatio.All(
        probatio.Coerce(int), probatio.Range(min=0, max=2)
    ),
    probatio.Optional(FluxLedServiceArgument.BRIGHTNESS): probatio.All(
        probatio.Coerce(int), probatio.Range(min=1, max=255)
    ),
}
SET_LIGHTS_DICT: VolDictType = {
    probatio.Required(FluxLedServiceArgument.LIGHTS): probatio.All(
        probatio.EnsureList(), probatio.Length(min=1), [LIGHTS_ITEM_SCHEMA]
    ),
    probatio.Optional(FluxLedServiceArgument.KEEP_OTHERS, default=False): cv.boolean,
    probatio.Optional(FluxLedServiceArgument.BRIGHTNESS): probatio.All(
        probatio.Coerce(int), probatio.Range(min=1, max=255)
    ),
    probatio.Optional(FluxLedServiceArgument.EFFECT): probatio.In(
        list(DRAWING_EFFECTS)
    ),
    probatio.Optional(FluxLedServiceArgument.SPEED_PCT): probatio.All(
        probatio.Coerce(int), probatio.Range(min=0, max=100)
    ),
    probatio.Optional(FluxLedServiceArgument.DENSITY): probatio.All(
        probatio.Coerce(int), probatio.Range(min=0, max=100)
    ),
    probatio.Optional(FluxLedServiceArgument.DIRECTION): probatio.In(list(DIRECTIONS)),
}
SET_MUSIC_MODE_DICT: VolDictType = {
    probatio.Optional(FluxLedServiceArgument.SENSITIVITY, default=100): probatio.All(
        probatio.Coerce(int), probatio.Percentage()
    ),
    probatio.Optional(FluxLedServiceArgument.BRIGHTNESS, default=100): probatio.All(
        probatio.Coerce(int), probatio.Percentage()
    ),
    probatio.Optional(FluxLedServiceArgument.EFFECT, default=1): probatio.All(
        probatio.Coerce(int), probatio.Range(min=0, max=16)
    ),
    probatio.Optional(FluxLedServiceArgument.LIGHT_SCREEN, default=False): bool,
    probatio.Optional(FluxLedServiceArgument.FOREGROUND_COLOR): probatio.All(
        probatio.Coerce(tuple), probatio.ExactSequence((cv.byte,) * 3)
    ),
    probatio.Optional(FluxLedServiceArgument.BACKGROUND_COLOR): probatio.All(
        probatio.Coerce(tuple), probatio.ExactSequence((cv.byte,) * 3)
    ),
}
SET_ZONES_DICT: VolDictType = {
    probatio.Required(FluxLedServiceArgument.COLORS): probatio.All(
        probatio.EnsureList(),
        probatio.Length(min=1, max=2048),
        [
            probatio.All(
                probatio.Coerce(tuple),
                probatio.ExactSequence((cv.byte, cv.byte, cv.byte)),
            )
        ],
    ),
    probatio.Optional(FluxLedServiceArgument.SPEED_PCT, default=50): probatio.All(
        probatio.Coerce(int), probatio.Percentage()
    ),
    probatio.Optional(
        FluxLedServiceArgument.EFFECT, default=MultiColorEffects.STATIC.name.lower()
    ): probatio.All(
        cv.string, probatio.In([effect.name.lower() for effect in MultiColorEffects])
    ),
}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Set up the services for the Magic Home integration."""

    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        FluxLedService.SET_CUSTOM_EFFECT,
        entity_domain=LIGHT_DOMAIN,
        schema=CUSTOM_EFFECT_DICT,
        func="async_set_custom_effect",
    )

    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        FluxLedService.SET_EXTENDED_EFFECT,
        entity_domain=LIGHT_DOMAIN,
        schema=SET_EXTENDED_EFFECT_DICT,
        func="async_set_extended_effect",
    )

    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        FluxLedService.SET_LIGHTS,
        entity_domain=LIGHT_DOMAIN,
        schema=SET_LIGHTS_DICT,
        func="async_set_lights",
    )

    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        FluxLedService.SET_ZONES,
        entity_domain=LIGHT_DOMAIN,
        schema=SET_ZONES_DICT,
        func="async_set_zones",
    )

    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        FluxLedService.SET_MUSIC_MODE,
        entity_domain=LIGHT_DOMAIN,
        schema=SET_MUSIC_MODE_DICT,
        func="async_set_music_mode",
    )
