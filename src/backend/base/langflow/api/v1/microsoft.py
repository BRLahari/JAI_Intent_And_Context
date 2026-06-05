from fastapi import APIRouter

router = APIRouter(prefix="/microsoft", tags=["Microsoft Connector"])


@router.get("/health", status_code=200)
async def microsoft_connector_health() -> dict[str, str]:
    return {"status": "ok", "service": "microsoft-connector"}
