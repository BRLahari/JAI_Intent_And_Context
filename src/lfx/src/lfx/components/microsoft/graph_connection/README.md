# Microsoft Graph Connection Infrastructure

This directory contains Microsoft Graph connection-management service/client infrastructure. It is not a public Microsoft application component folder.

Use this area for connection lifecycle helpers that support application components through `MicrosoftConnectorClient` and the connector service.

Do not add user-facing application components, tool schemas, or operation wrappers here; those belong in one of the allowed application folders such as `outlook_mail/`, `calendar/`, or `teams/`.

Code in this directory must not directly handle OAuth, refresh tokens, client secrets, connector internal API keys, or direct Microsoft API calls outside the connector platform boundary.
