# brainstorm

Brainstorm a spec for the current dev session. Reads from `spec.md` (already populated by `start` if an issue URL was given) and produces a finalized spec ready for `plan` or `file`.

## Inputs

- `spec.md` — preexisting content from `start` (sketch from raw issue, full spec from marker-tagged issue, or empty for free-form sessions)
- The task source as context (issue body, user prompt) — usually already captured in `spec.md`

## Outputs

- `spec.md` — the finalized spec
- `research.md` — codebase findings from the documentarian substep (blank-slate mode only; refine mode skips research)

## Process

1. **Read `spec.md`.** Two modes depending on what you find:
   - **`spec.md` is empty or has only sketch-level content** → blank-slate brainstorm. Continue to step 2.
   - **`spec.md` is already populated** (typically from `start` loading a marker-tagged issue, or a prior session): switch to **refine mode**. Skip the codebase research substep and the open-ended Q&A. Read the existing spec, then ask the user "What specifically about this spec needs to change?" Make the requested edits, run the self-review (step 6), and stop. Don't redo research or ask the original brainstorm questions — the spec was deliberately filed in this state.

   Read the task source thoroughly in either mode.

2. **Codebase research substep** (blank-slate only). Dispatch a documentarian-mode subagent (typically `Explore` or `general-purpose`) to answer 3-5 neutral questions about how the relevant areas of the codebase currently work. Frame the questions in terms of existing components and flows, not the desired feature — the subagent should describe what exists, not propose how to change it.
   - Use the negation rules in `references/documentarian-prompt.md` when dispatching.
   - Save findings to `research.md` (~300 lines max, prefer `file:line` references over prose).
   - **Class-of-bug analogues.** When the task framing is "fix X for set Y" (e.g., "fix this filter for these three roles"), include a question about other code paths through X — analogues that aren't in Y but might share the bug shape. Surfacing them at research time costs one extra question; surfacing them at PR-review time costs a follow-up issue or scope creep. Document the answer even if you decide to leave the analogues out of the spec — your `What we're NOT doing` section should reference them explicitly.
   - **Monitoring work (dashboards, alerts, thresholds): enums and absence.** Ask two more questions:
     - What values does each status metric actually take, and what does each one mean? "Not 1 means broken" is an assumption, and routine states such as a RAID scrub can last hours. Value mappings often already exist in a neighbouring dashboard.
     - How do existing panels and rules behave when the metric is absent? An `or vector(0)` fallback makes a dead collector read as a healthy 0. A link target that covers fewer series than the panel sends a drill-down to a dashboard without the problem.

     Both were missed once and turned into review findings.
   - **Generic / catch-all consumers.** When adding a new entity to a system that has a generic handler — a registry, an `unknown-X`/`default:` branch, a catch-all heuristic that processes "anything not explicitly known" — include a question: *what will automatically pick up this new thing, intended or not?* New actions/types/events often get silently consumed (or silently ignored) by such code. Surfacing it at research time is one question; missing it ships wrong behavior that passes tests and aggregate metrics (it only shows in a targeted/verbose run). Note the consumers in the spec's patterns-to-follow.
   - **Model, provider or service selection: where must it run?** When the task picks a model, provider or hosted service (a judge, a classifier, an embedding model, a fallback), ask *where it must run* before you list candidates: which provider, which account or project, which region, and which key the production path uses. Then check access during research with one cheap real call per candidate, or a list that is specific to the project. A public catalog is the same for every project, so it proves nothing. A candidate the production project cannot call is not a candidate. In one session, a broad gateway comparison ranked 7 models first. Only then did the user limit the choice to the project's own Vertex, which called 3 of them, so a provider change and a second paid replay followed.
   - Skip this step only if the change is so localized that codebase context is obvious (one-line tweaks, doc fixes).
   - **Verify research claims first-hand before they go into the spec.** The documentarian pass is a lead, not a source. Before a finding becomes something someone will act on, read the code, config or history yourself and cite the line you read. That covers a design decision, a scope line in "What we're NOT doing", a follow-up to file, or a statement in a PR. Documentarian output is usually right, which is exactly why unchecked claims slip through, and tests written against the spec won't catch a wrong one because they inherit the same assumption. Watch especially for:
     - **Premises that exempt a case from a security, isolation or correctness rule.** For example, "X is already torn down by then", or "Y can't happen concurrently".
     - **Claims about ownership or environment.** For example, "this is our own project", or "nothing else runs here".
     - **Claims about direction or history.** For example, "CLOUD-516 moved the range to 33000". A change's direction is easy to invert when summarising, and `git log --grep` settles it in seconds.

     If a claim can't be checked cheaply, mark it unverified in `research.md` and the spec rather than stating it as fact.

3. **Interactive Q&A** (blank-slate only). Ask one question at a time to develop the spec, grounded in `research.md`. Each question should build on previous answers. Propose your best judgment with the trade-offs from research, and ask to confirm or adjust — don't ask open-ended questions when you have a clear recommendation. Multiple choice preferred when feasible.
   - **Interrogate from both sides — mechanical *and* in-world.** Don't only ask "how should this work?" (implementation, data, edge cases); also ask "does this make sense diegetically / for the player's mental model?" For product/game/UX work the in-world question often reshapes the mechanic for the better (e.g., "why would this entity offer that?" can turn a generic feature into a grounded one). Treat the fiction/feel lens as a first-class design check, not a tangent.

4. **Keep proportional to complexity.** For small, well-defined issues, 2-4 questions covering key design decisions is enough. For larger or ambiguous issues, go deeper. If the design is obvious after a couple of questions, say so and offer to move to the spec.
   - **Flag feel-driven features.** If the feature is dominated by subjective visual / animation / interaction *feel* (shapes, motion, easing, layout density, juice) that a spec genuinely can't pin down, name that now and plan an **interactive-prototype phase** instead of routing to autonomous `execute`/`express` — see "Feel-driven features want a prototype" in SKILL.md. Tell: if the spec wants to say "tune by eye" or "TBD, adjust later," it's feel-driven, and a disposable slider-driven harness (gitignored `tmp/`) iterated with the user will converge far faster than spec → autonomous build.

5. **Save the spec to `spec.md`.** Use the structure in `references/spec-template.md`. At minimum: goal, current state, desired end state, design decisions (with reasoning), patterns to follow (with `file:line` refs from research), and an explicit "What we're NOT doing" section to lock scope.

6. **Spec self-review** (run in both modes after edits). Apply the **Readiness checklist** in `references/spec-template.md`. Fix any failures inline, then ask the user to review the written spec before moving to `plan`.

## When to go back

- **Blank-slate mode:** if research uncovers a constraint that invalidates the framing of the task, surface it and re-anchor the brainstorm before writing the spec.
- **Either mode:** if the spec, on self-review, reveals it's actually two specs that need to be split, say so and offer to decompose into sub-project specs — each gets its own session.
