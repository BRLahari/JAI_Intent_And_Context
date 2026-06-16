
## Step 5 upload contract completion — 2026-06-16

The workspace upload contract now returns runtime-readable `uri`/`filePath` values. Composer file chips normalize upload success into `{ attachmentId, filePath, name, mimeType, sizeBytes }` semantics and submit runtime `files[]` from `filePath`, while keeping the attachment id out of runtime payloads and display filenames.

Run-scoped uploads still write attachment audit rows. A shared source-flow upload route is available for authenticated shared workspaces before a run exists: `POST /api/v1/workspace/shared/flows/{source_flow_id}/attachments`.
