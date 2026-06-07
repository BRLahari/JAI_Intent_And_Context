# Microsoft Graph Connection

This directory is the only code ownership location for the `graph_connection` Microsoft application component area.

Future Component classes, tool schemas, operation wrappers, mock fixtures, and unit test helpers for `graph_connection` must live here or in the corresponding test mirror.

Do not scatter `graph_connection` application code in the Microsoft component root directory.

Components in this directory may only call the Microsoft Graph Connector Service through `MicrosoftConnectorClient`.

Components in this directory must not directly handle OAuth, refresh tokens, client secrets, or direct Microsoft API calls.
