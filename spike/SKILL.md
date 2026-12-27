---
name: spike
description: "Compare two or three throwaway implementations of an ambiguous or high-risk change before committing to one. Use when an issue has competing architectures or hidden coupling, or when a design decision needs a real diff instead of prose. Produces a recommendation with evidence and discards the spikes."
license: MIT
---

# Spike

Settle a design question with working code. Build the smallest version of each candidate approach, compare what each one actually costs, recommend one, and delete the work. A spike answers a question; it does not deliver a change.

## Decide whether a spike earns its cost

Run a spike when the issue has two or three plausible approaches, or when the answer depends on code you cannot judge from reading. Name the decision the spike must settle before you build anything. "Which seam this belongs in?" and "does this API make the common case honest?" are decisions. "Is this doable?" is not, because trying one approach answers it.

Do not spike when reading the code already settles the question, when only one approach is viable, or when the difference is a matter of taste. Say so and recommend the boring option instead.

## Frame the candidates

State each candidate as a short hypothesis with the seam it uses, for example "filter in the client" against "filter in the storage layer". Keep the set to two or three; a fourth rarely changes the recommendation.

Give every candidate the same question. If candidate A must handle pagination and candidate B need not, the comparison will measure different work.

## Isolate each spike

Work in a throwaway checkout per candidate, created from the same base. Use a separate git worktree cloned from the project, or a container when the spike needs the project's full test suite, service dependencies, or heavy toolchains. Never spike in the delivery checkout, and never in a branch that a pull request will use.

Keep the spikes unshared: no pushes, no pull requests, no board changes, no comments posted from a spike branch. A spike that reaches review is a delivery that skipped its specification.

## Build the smallest decisive slice

Implement only the part where the candidates differ. The goal is code that compiles, starts, or renders enough to expose the real shape of the change. Stub what does not bear on the decision, and write down each stub as a gap.

Make the spike run at least once through the path that matters: the command that reads the file, the query that returns the page, the render that shows the layout. A candidate that cannot reach that path is a finding about the candidate, not a reason to extend the spike.

Record surprises while the code is fresh. They are the highest-value output: a required schema change, an interface that forces `unwrap`, a test that cannot be written without a seam.

## Compare on evidence

Report what you observed in each spike. Use a table when the same rows apply to every candidate.

| Measure | Candidate A | Candidate B |
|---|---|---|
| Files and modules touched | | |
| Diff size | | |
| New types or public surface | | |
| Tests needed, and whether they could be written | | |
| Blockers found in real code | | |
| Rollback and migration cost | | |

Keep measured numbers separate from judgment. Copy a diff size or a test count from the run; do not estimate one. Label anything you inferred as inference, and name what you did not exercise.

## Recommend and record

State one recommendation, the reason it wins, and the conditions that would reverse it. Name what the losing candidates revealed that the recommendation should adopt, such as a test or an error path.

Post the comparison and the recommendation on the issue as a comment. Link the issue's specification or the next command to run, so the spec can be written against the evidence rather than the debate.

## Discard

Remove every spike worktree and branch after recording the result. Confirm that the delivery checkout is unchanged, and that the spike branches are gone. The recommendation is the artifact; the code was the instrument.

If a spike produced something worth keeping, name it as a follow-up issue or fold the idea into the recommendation. Do not graft spike code into the implementation without a fresh implementation pass, because the spike was built to answer a question, not to ship.
