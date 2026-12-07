import re

import jwt
from livekit import api as lk_api


def test_token_shape(client, settings):
    resp = client.post("/token")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {"url", "token", "room", "identity"}
    assert body["url"] == settings.livekit_public_url
    assert body["identity"] == "me"
    assert re.fullmatch(r"nano-[0-9a-f]{8}", body["room"])
    assert isinstance(body["token"], str) and len(body["token"]) > 20


def test_token_grants(client, settings):
    resp = client.post("/token")
    assert resp.status_code == 200
    body = resp.json()

    verifier = lk_api.TokenVerifier(settings.livekit_api_key, settings.livekit_api_secret)
    claims = verifier.verify(body["token"])
    assert claims.identity == "me"
    assert claims.video.room_join is True
    assert claims.video.room == body["room"]
    assert claims.video.can_publish is True
    assert claims.video.can_subscribe is True
    assert claims.video.can_publish_data is True

    raw = jwt.decode(
        body["token"],
        settings.livekit_api_secret,
        algorithms=["HS256"],
    )
    start = raw.get("nbf") or raw.get("iat")
    assert start is not None
    ttl = raw["exp"] - start
    assert abs(ttl - 6 * 3600) <= 60


def test_each_call_gets_a_new_room(client):
    r1 = client.post("/token").json()["room"]
    r2 = client.post("/token").json()["room"]
    assert r1 != r2
