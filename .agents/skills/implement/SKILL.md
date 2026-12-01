---
name: implement
description: "Implement a piece of work based on a spec or set of tickets."
disable-model-invocation: true
---

Implement the work described by the user in the spec or tickets.

If the user passes a ticket reference, fetch it from the issue tracker and state its title before starting. If the reference is ambiguous, ask.

Call the Skill tool with "tdd" where possible, at pre-agreed seams.

Run typechecking regularly, single test files regularly, and the full test suite once at the end.

Call the Skill tool with "code-review" on the working-tree changes against the starting revision. Supply the originating spec or ticket and include new files in the review. Apply and verify any fixes.

Follow Tripilot's `AGENTS.md` commit rules. Report the reviewed changes and verification results, and obtain the user's approval before committing on the current branch.
