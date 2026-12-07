"""LiveKit access token endpoint."""

from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Request
from livekit.api import AccessToken, VideoGrants

from nano_api.config import ApiSettings

router = APIRouter()


def mint_token(
    settings: ApiSettings,
    *,
    room: str,
    identity: str = "me",
    ttl: timedelta = timedelta(hours=6),
) -> str:
    """Create a signed LiveKit JWT for joining a single room."""
    token = (
        AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_grants(
            VideoGrants(
                room_join=True,
                room=room,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,
            )
        )
        .with_ttl(ttl)
    )
    return token.to_jwt()


@router.post("/token")
def create_token(request: Request) -> dict[str, str]:
    settings: ApiSettings = request.app.state.settings
    room = f"nano-{uuid.uuid4().hex[:8]}"
    identity = "me"
    jwt_token = mint_token(settings, room=room, identity=identity)
    return {
        "url": settings.livekit_public_url,
        "token": jwt_token,
        "room": room,
        "identity": identity,
    }
