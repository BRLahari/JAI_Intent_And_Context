from fastapi import APIRouter

from langflow.services.auth.microsoft_token_crypto import install_microsoft_refresh_token_crypto

install_microsoft_refresh_token_crypto()

router = APIRouter(prefix="/microsoft", tags=["Microsoft Connector"])


@router.get("/health", status_code=200)
async def microsoft_connector_health() -> dict[str, str]:
    return {"status": "ok", "service": "microsoft-connector"}
