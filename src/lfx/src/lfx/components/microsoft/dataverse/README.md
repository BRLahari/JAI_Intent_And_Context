# Microsoft Dataverse

This directory is the only code ownership location for the `dataverse` Microsoft application component area.

Future Component classes, tool schemas, operation wrappers, mock fixtures, and unit test helpers for `dataverse` must live here or in the corresponding test mirror.

Do not scatter `dataverse` application code in the Microsoft component root directory.

Components in this directory may only call the Microsoft Graph Connector Service through `MicrosoftConnectorClient`.

Components in this directory must not directly handle OAuth, refresh tokens, client secrets, or direct Microsoft API calls.
