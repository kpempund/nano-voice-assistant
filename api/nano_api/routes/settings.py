"""Settings GET/PUT endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from nano_api.settings_store import CHOICES, SettingsStore, validate_setting

router = APIRouter()


class SettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    ptt_key: str | None = Field(default=None, min_length=1, max_length=32)
    latency_overlay: bool | None = None
    display_name: str | None = Field(default=None, max_length=40)
    llm_provider: str | None = None
    openai_model: str | None = None
    claude_model: str | None = None
    efforts: dict[str, str] | None = None
    tts_provider: str | None = None
    paxa_voice: str | None = None
    wayu_voice: str | None = None
    stt_provider: str | None = None
    stt_boost: list[str] | None = None
    particle: str | None = None

    @field_validator(*CHOICES, "efforts", "stt_boost")
    @classmethod
    def known_choice(cls, value: Any, info: ValidationInfo) -> Any:
        if value is not None:
            validate_setting(info.field_name, value)
        return value

    @model_validator(mode="after")
    def reject_explicit_nulls(self) -> SettingsPatch:
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError(f"{name} must not be null")
        return self


def _store(request: Request) -> SettingsStore:
    return request.app.state.settings_store


@router.get("/settings")
def get_settings(request: Request) -> dict[str, Any]:
    return _store(request).get_all()


@router.put("/settings")
def put_settings(body: SettingsPatch, request: Request) -> dict[str, Any]:
    changes = {name: getattr(body, name) for name in body.model_fields_set}
    return _store(request).update(changes)
