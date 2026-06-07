# Microsoft Connector Contract Fix Plan

This document freezes the contract expectations for the Microsoft Graph Connector Service repair work. It is a tracking note only: this step must not change business logic, component behavior, or Python code.

## Current contract issues

- The operation registry currently exposes service-level operation names such as `graph.*` and `dataverse.rows.*`, while the Confluence contract describes application-level operation names. This makes tool names harder to read from the canvas and creates an inconsistent integration surface.
- The `/invoke` request and response envelope currently uses `success`, `result`, and `payload`, while the documented contract uses `ok`, `data`, `params`, and `body`.
- The `application` field currently uses a display label instead of a machine-readable `snake_case` identifier.
- The connector client `get_connection_status` response schema does not match the service contract.
- `/invoke` authentication failures are currently wrapped in a `200` response envelope instead of being returned as authentication errors.
- Confirmation and audit behavior has duplicate implementations across backend and `lfx`, which risks divergent policy decisions and inconsistent user-facing results.

## Goals for this repair round

- Use application-level operations consistently across registry, connector service invocation, client calls, component tool operations, tests, and examples.
- Standardize the request envelope so invocation inputs are carried by `params` and `body`.
- Standardize the response envelope as `ok`, `data`, `requires_confirmation`, `warnings`, and `error`.
- Place each application component implementation under `src/lfx/src/lfx/components/microsoft/<application>/` so each application owns its canvas-facing code and operation mapping.

## Frozen integration boundaries

The following boundaries must not be broken during this contract repair:

- Components must not directly call Microsoft Graph, Power BI, Fabric, or Dataverse APIs.
- Components must not handle OAuth flows, refresh tokens, or client secrets.
- Flow JSON must not persist refresh tokens.
- Tool operations must not be added unless they are present in the operation registry.

## Validation expectations

- Keep existing flows and saved component contracts compatible unless a legacy component and replacement path is explicitly introduced.
- Update examples and tests only when the contract implementation changes in a later step.
- Treat this file as the source of scope control for the contract-fix sequence: changes outside these goals require a separate plan update before implementation.
