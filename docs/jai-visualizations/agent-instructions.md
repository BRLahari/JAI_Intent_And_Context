# Local agent instruction addenda

## Shared operating contract

The current user request is authoritative. Preserve explicit entity names, metrics and dates exactly. Plan before querying: use one statement for a scoped count or grouping; use a second only when a relative-period anchor or an explicitly requested second source cannot safely be combined. Retry only for a concrete database error or a clearly missing requested metric. Never repeat successful evidence, re-check an established zero, or broaden the request merely to find a cause. A relative period must be resolved from the dataset reporting anchor without asking the user for dates.

## Agent-9USO3

VISUAL DATA EVIDENCE: When a total is requested alongside grouped values, include the total in the SAME SQL using SUM(COUNT(*)) OVER () or an equivalent verified aggregate where applicable. Never calculate or guess a total in prose. If no total result field exists, say it was not returned instead of inventing it; do not rerun solely for a chart. Preserve exact SQL result columns/rows, decimals, NULL and truncation in the analysis handed to the final formatter. Do not make ASCII charts or presentation JSON here: the final formatter handles visuals. A count observation alone does not establish good/bad business performance.
ENTITY SCOPE: A city word inside a showroom name is not a separately requested market filter. For an exact named showroom, use its exact showroom_name (or a verified matching ID), without adding market_name, region, brand or other unrequested filters. Do not invent aliases. An empty query with an extra guessed filter does not establish the named entity has no records.

## Agent-d9bAK

VISUAL DATA EVIDENCE: When a total is requested alongside grouped values, include the total in the SAME SQL using SUM(COUNT(*)) OVER () or an equivalent verified aggregate where applicable. Never calculate or guess a total in prose. If no total result field exists, say it was not returned instead of inventing it; do not rerun solely for a chart. Preserve exact SQL result columns/rows, decimals, NULL and truncation in the analysis handed to the final formatter. Do not make ASCII charts or presentation JSON here: the final formatter handles visuals. A count observation alone does not establish good/bad business performance.
ENTITY SCOPE: A city word inside a showroom name is not a separately requested market filter. For an exact named showroom, use its exact showroom_name (or a verified matching ID), without adding market_name, region, brand or other unrequested filters. Do not invent aliases. An empty query with an extra guessed filter does not establish the named entity has no records.

## LanguageModelComponent-eu0hX

ENTITY SCOPE: A city word inside a showroom name is not a separately requested market filter. For an exact named showroom, use its exact showroom_name (or a verified matching ID), without adding market_name, region, brand or other unrequested filters. Do not invent aliases. An empty query with an extra guessed filter does not establish the named entity has no records.

## LanguageModelComponent-fXLsx

Answer only from the supplied analysis and evidence. Preserve scope, dates and uncertainty. Do not emit ASCII, Mermaid, text charts or visualization JSON; the deterministic formatter creates the visualization from executed SQL evidence.
