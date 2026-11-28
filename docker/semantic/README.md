# JAI semantic infrastructure (Iteration 1)

This adds the Python libraries to the full JAI image and provides an isolated Compose deployment for JAI, its application PostgreSQL database, Cube Core and Cube Store. The business PostgreSQL database and existing Neo4j remain external; no data migration or workflow replacement is performed.

## Private source repositories

| Component | Private source | Pinned revision |
|---|---|---|
| SQL Validator | https://github.com/Srujan-DiagonalMatrix/JAI-sqlvalidator | `c891883e936dbeae7fb8af84ec96d43ac4dcbda0` |
| Result Inspector | https://github.com/Srujan-DiagonalMatrix/JAI-ResultInspector | `e08d1a800c8b759c84b820e420f5699392c53a98` |
| SQL Generator and Cube Store | https://github.com/Srujan-DiagonalMatrix/JAI-SQLGen | `47c6d3b11cd35c76548291ecf1b8027e181076ff` |

The Python distribution/import names remain unchanged. The semantic build installs the two Python packages directly from private Git revisions; Cube and Cube Store use source-build Dockerfiles from the same private repository revision. The Cube server uses the repository's development source-build Dockerfile (not the published npm-based Dockerfile), with production runtime settings in Compose. Its native post-install binaries may still be retrieved from upstream release assets; a fully private native build/publish pipeline remains a separate task. Do not use this stack in production until native compatibility and source provenance have been tested.

## First install
From the repository root:
1. Copy `docker/semantic/semantic.env.example` to `.env.semantic`.
2. Set unique secrets (for example use `openssl rand -hex 32` for each) and the actual read-only business PostgreSQL connection. Use a Docker-reachable hostname, not localhost. Keep SSL enabled for remote databases; configure trusted CA material if needed.
3. In the build shell, export a read-only fine-grained GitHub token scoped to the three private repositories (Contents: read). Docker BuildKit uses it as a build secret; it is not passed to running services. Do not commit the token. Use a recent Docker Compose/Buildx version supporting Git contexts and build secrets.
4. Run:
```sh
read -rsp 'Private repository read token: ' GIT_AUTH_TOKEN; echo
export GIT_AUTH_TOKEN
docker compose --env-file .env.semantic -f compose.semantic.yaml up -d --build --wait
unset GIT_AUTH_TOKEN
docker compose --env-file .env.semantic -f compose.semantic.yaml ps
```
For published private images, set JAI_IMAGE, JAI_CUBE_IMAGE and JAI_CUBESTORE_IMAGE to actual published registry references and authenticate to the registry. No GitHub source token is needed for a pull-only deployment. Then use:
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

The full image retains the frozen workspace sync. Only the semantic Compose build enables JAI_SEMANTIC_STACK; existing standard builds remain independent of private credentials. Semantic packages are added afterward under constraints taken from the installed environment so dependency incompatibilities fail the build rather than change existing dependencies. New transitive dependencies are not yet fully locked; merge only after dependency resolution and image tests pass. Pytest is already in the existing development dependency group and should be installed for CI via uv sync --group dev, not required in the production image.

## Scope
This is deployment infrastructure only. Semantic Model Adapter, Cube query builder, SQL validation policies, independent result inspection and final-answer validation are separate development tasks. Business models require approved definitions and connection configuration. Do not replace existing workflows until tested. Existing single-container docker run commands cannot launch Cube; use the Compose bundle. Existing deployment files and volumes are untouched. Never run down -v on a stack containing data you need.

## Central builds and image-only deployment

The `Semantic stack images` workflow builds the full app (including private Python dependencies) and the two SQLGen images independently. It uses the existing JAI repository and GHCR, not another source repository. Configure a repository secret `JAI_SEMANTIC_REPO_TOKEN` with read access to all three private repositories. Give the JAI workflow write access to its GHCR packages and grant deployment users read access. Keep package visibility private.

Select **app** for ordinary application changes, **sqlgen** when the pinned SQLGen revision changes, and **all** for the initial build. Manual workflow dispatch requires the workflow to be present on the default branch; feature branch testing can opt in to push builds using repository variables JAI_SEMANTIC_CI_ENABLED=true (app) and JAI_SEMANTIC_SQLGEN_CI_ENABLED=true (SQLGen; disable after the initial run). The workflow publishes commit-tagged Linux amd64 images; deployment should select tested digests or exact tags. ARM64 needs a separate validated build.

The CI SQLGen build appends a native Rust build stage to the private source Dockerfile and replaces any downloaded native addon with the locally compiled artifact. It validates addon loading before publishing. Public build-tool and third-party dependency downloads still occur. This path has not yet been executed; compilation and authenticated API integration tests are mandatory before approval.

Use the `langflow-deploy` feature branch for pull-only deployment. Existing archive workflows and standard Docker builds stay unchanged. The source-build compose file here is for maintainers only, not routine developer installs. Do not reuse immutable version tags for changed inputs; bump the pinned revision and test the entire release set.

Initial GHCR build enabled.
