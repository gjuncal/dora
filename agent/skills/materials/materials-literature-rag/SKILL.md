# Materials Literature RAG

## When to use

Use for materials-science literature lookup, RAG-assisted synthesis, paper notes, and extracting property relationships.

## Expected inputs

- Research question.
- Material system, method, property, or paper/source constraints.
- Desired output style, such as summary, table, or comparison.

## Allowed tools

- `rag_search`
- `file_read`
- `word_create` with approval when the user asks for a document
- `shell` with approval only for local analysis commands

## Output format

1. Direct answer.
2. Evidence by source.
3. Uncertainties or missing context.
4. Suggested next query or experiment.

## Guidance

- Keep source traceability.
- Do not overstate conclusions from retrieved snippets.
- Separate measured evidence from inference.
