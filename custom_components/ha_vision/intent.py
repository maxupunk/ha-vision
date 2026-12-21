"""Assist intent handler for HA Vision ('Who is in <camera>?')."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import intent
import voluptuous as vol

from .api import EngineConnectionError, EngineError
from .const import DOMAIN, INTENT_WHO_IS_THERE
from .models import IdentifyResult
from .services import resolve_camera

_DATA_INTENT_REGISTERED = f"{DOMAIN}_intent_registered"


def _join_names(names: list[str], conjunction: str) -> str:
    """Join human names naturally (e.g. 'Maxuel, Debora e Dominik')."""
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} {conjunction} {names[-1]}"


def _format_speech(
    camera_name: str,
    results: list[IdentifyResult],
    *,
    is_pt: bool,
) -> str:
    """Format a natural spoken response in pt-BR or English."""
    # Deduplicate recognized persons keeping highest confidence.
    known_by_key: dict[str, tuple[str, float]] = {}
    unknown_count = 0
    for item in results:
        if item.known and item.person:
            key = item.person_id or item.person.casefold()
            existing = known_by_key.get(key)
            if existing is None or item.confidence > existing[1]:
                known_by_key[key] = (item.person, item.confidence)
        else:
            unknown_count += 1

    known_list = list(known_by_key.values())

    if is_pt:
        if len(known_list) == 1 and unknown_count == 0:
            name, conf = known_list[0]
            pct = round(conf * 100)
            return f"Estou vendo {name} na {camera_name} ({pct}%)."
        if len(known_list) >= 1 and unknown_count == 0:
            joined = _join_names([n for n, _ in known_list], "e")
            return f"Estou vendo {joined} na {camera_name}."
        if len(known_list) >= 1 and unknown_count > 0:
            joined = _join_names([n for n, _ in known_list], "e")
            unk = (
                "uma pessoa desconhecida"
                if unknown_count == 1
                else f"{unknown_count} pessoas desconhecidas"
            )
            return f"Estou vendo {joined} e {unk} na {camera_name}."
        if unknown_count == 1:
            return f"Há uma pessoa desconhecida na {camera_name}."
        if unknown_count > 1:
            return f"Há {unknown_count} pessoas desconhecidas na {camera_name}."
        return f"Não reconheço ninguém na {camera_name} no momento."

    if len(known_list) == 1 and unknown_count == 0:
        name, conf = known_list[0]
        pct = round(conf * 100)
        return f"I see {name} at {camera_name} ({pct}%)."
    if len(known_list) >= 1 and unknown_count == 0:
        joined = _join_names([n for n, _ in known_list], "and")
        return f"I see {joined} at {camera_name}."
    if len(known_list) >= 1 and unknown_count > 0:
        joined = _join_names([n for n, _ in known_list], "and")
        unk = "an unknown person" if unknown_count == 1 else f"{unknown_count} unknown people"
        return f"I see {joined} and {unk} at {camera_name}."
    if unknown_count == 1:
        return f"There is an unknown person at {camera_name}."
    if unknown_count > 1:
        return f"There are {unknown_count} unknown people at {camera_name}."
    return f"I don't see anyone recognized at {camera_name} right now."


class HaVisionWhoIsThereIntentHandler(intent.IntentHandler):
    """Handle 'Who is in {camera}?' / 'Quem está na {camera}?' voice queries."""

    intent_type = INTENT_WHO_IS_THERE
    description = "Identify who is currently visible on a HA Vision camera"
    slot_schema = {vol.Required("camera"): str}

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        """Resolve the camera, run on-demand identify, and return natural speech."""
        slots = self.async_validate_slots(intent_obj.slots)
        camera_query = str(slots["camera"]["value"]).strip()
        is_pt = (intent_obj.language or "").lower().startswith("pt")
        response = intent_obj.create_response()

        resolved = resolve_camera(intent_obj.hass, camera_query=camera_query)
        if resolved is None:
            speech = (
                f"Não encontrei a câmera {camera_query}."
                if is_pt
                else f"I couldn't find the camera {camera_query}."
            )
            response.async_set_speech(speech)
            return response

        entry, camera_id, camera_name = resolved
        try:
            results = await entry.runtime_data.client.identify(camera_id, duration_s=3.0)
        except EngineConnectionError:
            speech = (
                "O motor HA Vision está indisponível no momento."
                if is_pt
                else "The HA Vision engine is currently unavailable."
            )
            response.async_set_speech(speech)
            return response
        except EngineError as err:
            speech = (
                f"Não foi possível verificar a câmera {camera_name}: {err.message}."
                if is_pt
                else f"Could not check camera {camera_name}: {err.message}."
            )
            response.async_set_speech(speech)
            return response

        response.async_set_speech(_format_speech(camera_name, results, is_pt=is_pt))
        return response


def async_register_intents(hass: HomeAssistant) -> None:
    """Register HA Vision Assist intents idempotently."""
    if hass.data.get(_DATA_INTENT_REGISTERED):
        return
    intent.async_register(hass, HaVisionWhoIsThereIntentHandler())
    hass.data[_DATA_INTENT_REGISTERED] = True


async def async_setup_intents(hass: HomeAssistant) -> None:
    """Set up HA Vision intents when discovered by Home Assistant's intent component."""
    async_register_intents(hass)
