# JAI semantic infrastructure (Iteration 1)

This adds the Python libraries to the full JAI image and provides an isolated Compose deployment for JAI, its application PostgreSQL database, Cube Core and Cube Store. The business PostgreSQL database and existing Neo4j remain external; no data migration or workflow replacement is performed.

## First install
From the repository root:
1. Copy `docker/semantic/semantic.env.example` to `.env.semantic`.
2. Set unique secrets (for example use `openssl rand -hex 32` for each) and the actual read-only business PostgreSQL connection. Use a Docker-reachable hostname, not localhost. Keep SSL enabled for remote databases; configure trusted CA material if needed.
3. Run:
```sh
docker compose --env-file .env.semantic -f compose.semantic.yaml up -d --build --wait
docker compose --env-file .env.semantic -f compose.semantic.yaml ps
```
For a published, semantic-enabled JAI image, set JAI_IMAGE in the env file, then use:
```sh
docker compose --env-file .env.semantic -f compose.semantic.yaml pull
docker compose --env-file .env.semantic -f compose.semantic.yaml up -d --no-build --wait
```
Open http://localhost:7860. Cube and Cube Store are not published on host ports. Do not publish them without proper access controls.

## Verify
The image build imports all seven runtime packages and runs uv pip check. To verify runtime imports:
```sh
docker compose --env-file .env.semantic -f compose.semantic.yaml exec jai python -c "import pydantic,sqlglot,great_expectations,neo4j,yaml,psycopg,httpx; print('OK')"
```
The supplied installation_check Cube model is a smoke-test model, not a business schema. Test authenticated /meta, /sql and /load before rollout. The JAI_CUBE_URL and JAI_CUBE_API_SECRET environment variables are reserved for the upcoming custom workflow component; existing workflows do not consume them yet.

The full image retains the frozen workspace sync. Semantic packages are added afterward under constraints taken from the installed environment so dependency incompatibilities fail the build rather than change existing dependencies. New transitive dependencies are not yet fully locked; merge only after dependency resolution and image tests pass. Pytest is already in the existing development dependency group and should be installed for CI via uv sync --group dev, not required in the production image.

## Scope
This is deployment infrastructure only. Semantic Model Adapter, Cube query builder, SQL validation policies, independent result inspection and final-answer validation are separate development tasks. Business models require approved definitions and connection configuration. Do not replace existing workflows until tested. Existing single-container docker run commands cannot launch Cube; use the Compose bundle. Existing deployment files and volumes are untouched. Never run down -v on a stack containing data you need.
