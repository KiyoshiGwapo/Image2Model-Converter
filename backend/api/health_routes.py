"""Health and system information endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter

from backend.config import APP_NAME, APP_VERSION, get_settings
from backend.utils.file_manager import storage_status
from backend.utils.hardware import system_info

router = APIRouter(tags=["system"])


@router.get("/health")
def health() -> dict:
    """Return application and storage status. Used by the frontend and tests."""
    return {
        "status": "ok",
        "app": APP_NAME,
        "version": APP_VERSION,
        "time": datetime.now(timezone.utc).isoformat(),
        "storage": storage_status(),
        "system": system_info(),
        "limits": {"max_upload_mb": get_settings().max_upload_mb},
    }
