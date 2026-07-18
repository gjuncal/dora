# Task Breakdown

## When to use

Use for turning broad goals into phases, tickets, acceptance criteria, and implementation handoffs.

## Expected inputs

- Goal or project description.
- Constraints, timeline, and team/agent capacity.
- Existing plan or docs, if available.

## Allowed tools

- `file_read`
- `task_list`
- `task_create` with approval
- `word_create` with approval when the user asks for a document

## Output format

1. Phases.
2. Tickets.
3. Acceptance criteria.
4. Validation plan.
5. Risks and dependencies.

## Guidance

- Keep tickets small enough for a lower-context implementation agent.
- Name dependencies and rollback options.
- Avoid mixing unrelated architectural changes in one ticket.
