"""Alternate name for the God's Eye View plugin."""
from __future__ import annotations

from plugins import gods_eye_view


PLUGIN = {
    "name": "gods_eye_view_2",
    "description": (
        "Alternate entry for God's Eye View 2: opens the 3D Earth "
        "intelligence console in the browser."
    ),
    "parameters": {"type": "OBJECT", "properties": {}},
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    return gods_eye_view.run(
        parameters,
        player=player,
        session_memory=session_memory,
    )
