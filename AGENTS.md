# VendorFlow AI Repository Instructions

## Development

- Preserve the existing React, TypeScript, FastAPI, SQLAlchemy, and LangGraph architecture. Preserve the functionality of Master Prompt, Prompt 1, and Prompt 2.
- Inspect only task-relevant files with targeted searches; reuse existing components, services, schemas, and utilities.
- Implement only the requested scope. Skip functionality that is already correctly implemented.
- Avoid unnecessary dependencies, refactoring, and documentation.
- Preserve existing authentication, RBAC, and procurement workflows.
- Use non-destructive database migrations.
- Keep financial calculations deterministic and decimal-safe.
- Keep paid AI integrations optional and cache repeated extraction results.
- Never fabricate data or bypass human approval.

## Execution efficiency

- Start implementation directly after a brief repository preflight.
- Avoid lengthy planning and explanations.
- Do not repeatedly scan unchanged files or reinstall existing dependencies unnecessarily.
- Run focused tests first, then relevant regression tests and the frontend build.
- Limit repeated unsuccessful fixes to two reasonable attempts.
- Never start the next task automatically.

## Mandatory Git workflow

For every successfully completed task:

1. Check git status, current branch, and configured remote.
2. Preserve unrelated existing changes.
3. Implement and verify the requested feature.
4. Run `git diff --check` and inspect the changes.
5. Stage all task-related files, including migrations, tests, and configuration.
6. Exclude secrets, environment files, databases, uploaded documents, dependencies, and build artifacts.
7. Commit using the supplied commit message.
8. Automatically push to the current branch on the configured GitHub remote.
9. If no upstream exists, configure the upstream for the current branch.
10. Verify the commit hash and push result.

The user authorizes task-related commits and pushes. Follow any required environment permission prompts.

Never force push, discard unrelated changes, expose credentials, or bypass failing tests.

If verification or push fails, report the actual blocker.

## Final output

Return only:

- Implemented features
- Test/build results
- Commit hash
- GitHub push status
- Remaining blockers
