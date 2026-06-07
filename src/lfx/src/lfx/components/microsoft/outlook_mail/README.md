# Microsoft Outlook Mail

This directory is the only code ownership location for the `outlook_mail` Microsoft application component area.

Future Component classes, tool schemas, operation wrappers, mock fixtures, and unit test helpers for `outlook_mail` must live here or in the corresponding test mirror.

Do not scatter `outlook_mail` application code in the Microsoft component root directory.

Components in this directory may only call the Microsoft Graph Connector Service through `MicrosoftConnectorClient`.

Components in this directory must not directly handle OAuth, refresh tokens, client secrets, or direct Microsoft API calls.
