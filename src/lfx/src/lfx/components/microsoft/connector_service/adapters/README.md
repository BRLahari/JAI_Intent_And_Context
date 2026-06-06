# Microsoft connector mock adapter contract

The repository does not contain a separate Phase 1/2/3 Confluence response-schema source of truth for Microsoft connector mock results. Until that schema is added, `MockMicrosoftAdapter` uses `OperationSpec.response_fields` from `lfx.components.microsoft.connector_service.registry.operations` as the authoritative allow-list for response top-level fields.

Mapping rules:

- Mock result dictionaries contain only keys listed in the operation's `response_fields`.
- `graph.me.get` maps its profile fields to deterministic `id`, `displayName`, `mail`, and `userPrincipalName` values.
- Collection response fields (`users`, `messages`, `events`, `files`, `workspaces`, `reports`, `datasets`, `items`, `tables`, and `rows`) map to one-item deterministic lists.
- Object response fields (`message`, `event`, `file`, `item`, and `row`) map to deterministic objects.
- Confirmation-gated write/destructive operations are assumed to be called only after invoke-layer confirmation succeeds; the adapter returns the operation's mock success fields such as `message_id`, `deleted`, `success`, or object fields.
- Mock IDs are deterministic. They are derived from the operation name and stable request payload ID fields (`id` and `*_id`) rather than randomness or the current time.

Unit tests in `src/backend/tests/unit/components/microsoft/test_mock_adapter.py` lock this contract by asserting that every mock result contains exactly the registered top-level response fields and no token material.
