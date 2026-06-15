# PowerPoint Components

PowerPoint components will use the shared Microsoft connector client and the `powerpoint.*` operation registry entries.

They must not call Microsoft APIs directly or handle OAuth tokens, connector API keys, client secrets, authorization codes, or bearer token material.

## First-release contract

PowerPoint uses the shared connector service boundary and the `powerpoint` application value. Files are read from the user's OneDrive personal drive through registered connector operations; components must not accept arbitrary Microsoft API URLs, hosts, paths, or headers.

Supported operations include search, metadata lookup, download, read-only `extract_text`, create from template, add slide, update slide, upload, replace, and delete. The first write release creates a new presentation by default and limits slide updates to text, image, and table placeholders. Template placeholders use `{{placeholder_name}}`, where `placeholder_name` matches `^[a-z0-9_]+$`.

`.pptx` files are processed directly. `.ppt` files require the connector's conversion abstraction before editing or extracting content; if conversion is unavailable, the operation returns the standard `ok=false` envelope rather than mutating the source file. `extract_text` is read-only and must not create local RAG index side effects.
