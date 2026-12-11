"""Alternate name for the Planet Watch plugin."""
from __future__ import annotations

from plugins import planet_watch


PLUGIN = {
    "name": "planet_watch_2",
    "description": (
        "Alternate entry for Planet Watch 2: opens and controls the "
        "interactive Earth globe on the HUD."
    ),
    "brief": (
        "Alternate Earth 3D view: globe or map, weather, earthquakes, "
        "disasters, satellites and ISS."
    ),
    "parameters": planet_watch.PLUGIN["parameters"],
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    return planet_watch.run(
        parameters,
        player=player,
        session_memory=session_memory,
    )
