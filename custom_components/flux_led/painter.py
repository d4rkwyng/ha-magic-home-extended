"""The card that paints single lights, and the commands that it uses.

Not part of the Home Assistant core integration.
"""

from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import probatio

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components import websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.light import DATA_COMPONENT
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.loader import async_get_integration

from .const import DOMAIN
from .drawing import DRAWING_EFFECTS, DRAWING_SCHEMA, Drawing

if TYPE_CHECKING:
    from .light import FluxLight

CARD_URL: Final = "/flux_led_painter/magic-home-painter.js"
CARD_FILE: Final = Path(__file__).parent / "www" / "magic-home-painter.js"

_NAME: Final = probatio.All(cv.string, probatio.Strip, probatio.Length(min=1, max=40))


async def async_setup_painter(hass: HomeAssistant) -> None:
    """Register the commands, and load the card in every dashboard."""
    websocket_api.async_register_command(hass, _ws_get)
    websocket_api.async_register_command(hass, _ws_save)
    websocket_api.async_register_command(hass, _ws_delete)

    if "frontend" not in hass.config.components:
        return
    from homeassistant.components.frontend import add_extra_js_url  # noqa: PLC0415

    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(CARD_FILE), cache_headers=False)]
    )
    integration = await async_get_integration(hass, DOMAIN)
    add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")


@callback
def _light(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> FluxLight:
    """Return the light of a command if the user may control it."""
    entity_id = msg["entity_id"]
    if not connection.user.permissions.check_entity(entity_id, POLICY_CONTROL):
        raise Unauthorized(entity_id=entity_id)
    component = hass.data.get(DATA_COMPONENT)
    entity = component.get_entity(entity_id) if component else None
    if (
        entity is None
        or entity.platform.platform_name != DOMAIN
        or not getattr(entity, "extended", None)
    ):
        raise HomeAssistantError(f"{entity_id} does not have individual lights")
    return entity  # type: ignore[return-value]


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "flux_led/painter/get",
        probatio.Required("entity_id"): cv.entity_id,
    }
)
@websocket_api.async_response
async def _ws_get(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the light count, the saved designs and the current drawing."""
    extended = _light(hass, connection, msg).extended
    current = extended.known
    connection.send_result(
        msg["id"],
        {
            "count": extended.light_count,
            "effects": list(DRAWING_EFFECTS),
            "designs": {
                name: design.as_dict() for name, design in extended.designs.items()
            },
            "current": current.as_dict() if isinstance(current, Drawing) else None,
            "unknown": extended.shows_drawing and not current,
        },
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "flux_led/painter/save",
        probatio.Required("entity_id"): cv.entity_id,
        probatio.Required("name"): _NAME,
        probatio.Required("design"): DRAWING_SCHEMA,
    }
)
@websocket_api.async_response
async def _ws_save(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Save a design."""
    extended = _light(hass, connection, msg).extended
    await extended.async_save_design(msg["name"], msg["design"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "flux_led/painter/delete",
        probatio.Required("entity_id"): cv.entity_id,
        probatio.Required("name"): str,
    }
)
@websocket_api.async_response
async def _ws_delete(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete a design."""
    extended = _light(hass, connection, msg).extended
    await extended.async_delete_design(msg["name"])
    connection.send_result(msg["id"])
