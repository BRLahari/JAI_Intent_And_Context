# Microsoft Connector Components

Development branch: ms-connector

Service route base: /api/v1/microsoft

## Development rules

- Components must call Connector Service via `connection_id`.
- No refresh token in flow JSON.
- Mock mode is required for parallel component development.

## Directory ownership

- `src/lfx/src/lfx/components/microsoft/`: contract, operation registry, connector client, service domain logic, adapters, mock catalog.
- `src/backend/base/langflow/api/v1/microsoft.py`: FastAPI router thin wrapper only, delegating to lfx service code.
- `src/backend/base/langflow/services/database/models/microsoft_connector/`: SQLModel table models only, for backend database model registration.
