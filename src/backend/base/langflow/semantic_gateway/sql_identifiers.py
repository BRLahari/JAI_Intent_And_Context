"""PostgreSQL identifier security for the JAI Semantic Gateway."""

from sqlglot import exp

from .sql_scope import (
    ScopeValidationError,
    identifier_name,
)


def validate_identifiers(
    ast: exp.Expr,
) -> tuple[str, ...]:
    """Validate identifiers before SQL scope resolution."""

    errors = []

    # Apply identical identifier restrictions to every
    # query, including simple SELECT statements.
    for identifier in ast.find_all(exp.Identifier):

        try:
            identifier_name(identifier)

        except ScopeValidationError as exc:
            errors.append(str(exc))

    if errors:
        return tuple(dict.fromkeys(errors))

    # Detect duplicate CTE names after PostgreSQL
    # identifier normalization.
    for with_clause in ast.find_all(exp.With):

        names = set()

        for cte in with_clause.expressions:

            alias = cte.args.get("alias")

            if not isinstance(alias, exp.TableAlias):
                errors.append("INVALID_CTE_IDENTIFIER")
                continue

            name = identifier_name(alias.this)

            if name in names:
                errors.append("DUPLICATE_CTE_IDENTIFIER")

            names.add(name)

    # Detect duplicate source aliases within each
    # independent SELECT scope.
    for select in ast.find_all(exp.Select):

        sources = []

        from_clause = select.args.get("from_")

        if from_clause is not None:
            sources.append(from_clause.this)

        for join in select.args.get("joins") or ():
            sources.append(join.this)

        names = set()

        for source in sources:

            alias = source.args.get("alias")

            if isinstance(alias, exp.TableAlias):

                name = identifier_name(alias.this)

            elif isinstance(source, exp.Table):

                name = identifier_name(source.this)

            else:
                errors.append("INVALID_SOURCE_IDENTIFIER")
                continue

            if name in names:
                errors.append("DUPLICATE_SOURCE_IDENTIFIER")

            names.add(name)

    return tuple(dict.fromkeys(errors))
