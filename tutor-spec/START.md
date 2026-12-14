# Developer handoff
Extract this directory under the target repository as tutor-spec/ or open it as a new repository. If the target has a CLAUDE.md, preserve it. Open Claude Code at the repository root and paste the prompt below. Keep these handoff files together. For a visual reference open Map.html directly. course.json contains a proposed pilot mapping, not an approved syllabus.

## Paste once
Read tutor-spec/CLAUDE.md, tutor-spec/START.md, tutor-spec/course.json and tutor-spec/steps/ in numeric order. If the package is the repository root use the same paths without tutor-spec/. Inspect Map.html as an interaction reference. Implement the actual integrated frontend, backend, database, worker and tests. Start with step 01 and continue through the last step, maintaining STATUS.md. Preserve existing work. Build runnable vertical slices, follow each acceptance gate and do not stop at scaffolding or a plan. Use the supplied course for local demo only. Keep external providers off unless configured and authorised. Never claim external integration from mock tests. Report the local URL, setup, test results, migration status and remaining limitations.

## Resume
Read the build contract and STATUS.md, inspect git diff and run the last checkpoint tests. Resume the earliest incomplete numbered prompt. Continue in order without rewriting working modules.

## Single-module mode
Read the build contract and dependencies, then paste one steps/ file. Use the same conventions and contracts. Integrate missing prerequisites first. Include UI, backend, tests and documented commands.

## Pilot sign-off
Use demo → review → staged pilot → rollout. Confirm actual university handout, PO/PSO codes and attainment formula, source rights, local language review, ERP contract, proctor adapter, evidence retention and cost limits before real use. Technical completion is separate from academic sign-off. No real student data in the demo. A human reviewer must reconcile the proposed 39 concept labels and dependencies with the actual SLM.
