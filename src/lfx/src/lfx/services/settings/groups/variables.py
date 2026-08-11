import os

from pydantic import BaseModel, field_validator

from lfx.services.settings.constants import AGENTIC_VARIABLES, VARIABLES_TO_GET_FROM_ENVIRONMENT


class VariablesSettings(BaseModel):
    """Global variable store, environment-variable bridge, and experimental feature toggles."""

    variable_store: str = "db"
    """The store can be 'db' or 'kubernetes'."""

    fallback_to_env_var: bool = True
    """If set to True, Global Variables set in the UI will fallback to a environment variable
    with the same name in case Langflow fails to retrieve the variable value."""

    store_environment_variables: bool = True
    """Whether to store environment variables as Global Variables in the database."""

    variables_to_get_from_environment: list[str] = VARIABLES_TO_GET_FROM_ENVIRONMENT
    """List of environment variables to get from the environment and store in the database."""

    # Agentic Experience
    agentic_experience: bool = False
    """If set to True, Langflow will start the agentic MCP server that provides tools for
    flow/component operations, template search, and graph visualization."""

    # Developer API
    developer_api_enabled: bool = False
    """If set to True, Langflow will enable developer API endpoints for advanced debugging and introspection."""

    # Answer cache (Agent Workspace answer reuse)
    answer_cache_enabled: bool = False
    """If set to True, repeat questions in the Agent Workspace are looked up against previously
    answered ones so prior work can be reused instead of re-running the full agent."""

    answer_cache_shadow_mode: bool = True
    """If set to True, the answer cache records what it would have reused without ever serving it.
    This is the safe default: it produces real hit-rate and false-positive numbers before any user
    is shown a reused answer. Serving only happens when this is explicitly turned off."""

    answer_cache_similarity_threshold: float = 0.78
    """Minimum cosine similarity for a stored question to be considered the same question.

    Calibrated against this deployment's real question history rather than chosen by feel.
    Genuine paraphrases measured 0.79-0.95 ("Which SKUs are at highest stockout risk?" vs
    "What items have the greatest stockout risk?" scores 0.792), so the previous 0.92 caught
    only near-identical text and discarded most real repeats.

    Lowering it is safe because precision comes from the deterministic guards, not from this
    number: the dangerous pairs in the corpus (highest vs lowest, 0.923) score *higher* than
    most genuine repeats, so no threshold can separate them and only the guards can. Raising
    this back up trades away hits without buying safety."""

    answer_cache_max_candidates: int = 5
    """How many nearest questions to retrieve per lookup before guarding and freshness checks."""

    answer_cache_embedding_model: str = "text-embedding-3-small"
    """Embedding model used to recognise reworded repeats. Changing it invalidates existing
    vectors, so entries record the model they were embedded with and are ignored on mismatch."""

    answer_cache_qdrant_url: str = "http://localhost:6333"
    """Qdrant endpoint holding the question index. The semantic tier degrades to exact-match
    only if this is unreachable; it never fails a run."""

    answer_cache_qdrant_api_key: str | None = None
    """Optional Qdrant API key. Leave unset for an unauthenticated local instance."""

    @field_validator("variables_to_get_from_environment", mode="before")
    @classmethod
    def set_variables_to_get_from_environment(cls, value):
        if isinstance(value, str):
            value = value.split(",")

        result = list(set(VARIABLES_TO_GET_FROM_ENVIRONMENT + value))

        # Add agentic variables if agentic_experience is enabled
        # Check env var directly since we can't access instance attributes in validator
        if os.getenv("LANGFLOW_AGENTIC_EXPERIENCE", "true").lower() == "true":
            result.extend(AGENTIC_VARIABLES)

        return list(set(result))
