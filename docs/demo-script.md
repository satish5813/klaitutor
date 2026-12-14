# Demo script (about 20 minutes)

Local only. Start with `scripts/dev.sh`, open http://localhost:3000. Demo accounts are `<role>@demo.example.org`
(admin, coordinator, faculty, auditor, learner1, learner2); their generated passwords are in
`apps/api/var/dev-credentials.json`. Everything shown is labelled demo data, not an approved syllabus.
AI is off by default; the whole script works that way. To show drafting, set `AI_MODE=fixture` (local, no cost).

## 1 Course team (coordinator, 4 min)
1. Sign in as coordinator. **New course** shows the intake wizard: details, outcomes, then sources with rights
   (PDF handout or the saved HTML course page). **Parse from sources** shows what was found: modules, weeks,
   topics, COs with Bloom level, and lines it could not place.
2. **Generation**: approve the structure, build one topic. With AI off the lesson is an empty template; **Material →
   Edit lesson** shows the matching passages from the uploaded notes beside each section.
3. **Students & classes**: check Departments & programmes (MGMT, BBA-2026); download the students template, upload it, read the preview (bad rows are listed by row
   number), apply. Open a class, enrol by roll number, create temporary passwords (shown once, CSV).
4. **Knowledge graph**: the demo course's concepts and prerequisites (for example W3.1 joins needs F4 foreign keys).
5. **Release review**: the queue, a diff, accept or request changes; the release check lists blockers and warnings
   (Telugu drafts are warnings: learners never see unapproved translations).

## 2 Learner, SQL slice (learner2, 7 min)
1. **Learn** → the course map. Concepts with nothing approved yet are labelled *Material in preparation*.
2. Open *W3.1 Joins* → **Check what I know** → **Start the check**: answer the joins questions wrong and the foreign-key question wrong.
   The result traces the gap back to F4 and explains why, in plain words.
3. The plan sends you to F4 first. Open the lesson; press **I didn't understand** to get *Another way in* (flashcards or a case),
   with the reason shown.
4. **Practice** F4: a wrong answer gets a hint, never the answer; a right answer shows the worked solution. Questions
   come from different contexts so the check is not just memory of one example.
5. Run the SQL exercise (read-only runner) for W3.1 and see the row-by-row fan-out simulation.
6. **Revise** shows recalls when due; **Progress** shows learning gain on comparable questions.

## 3 Learner, non-coding KPI slice (learner2, 3 min)
1. Open *W7.2* (conversion funnels and KPIs): no code, numeric and case questions, a funnel case memo under
   **Coursework**, and an oral viva (**Viva**) with typed fallback when the microphone is not allowed.

## 4 Faculty (faculty, 4 min)
1. **Faculty desk** → **Your classes** → the class view: heatmap, click a learner for their map and attempt timeline
   (this access is audited), question quality, common error patterns, the inbox (class patterns open a content
   review and never name learners).
2. **Attainment**: formula labelled provisional, per-learner working, coverage, suppression of small groups, CSV and
   PDF downloads (audited).
3. **Grading**, **Session reviews**: human decisions only; nothing is decided automatically.

## 5 Admin (admin, 2 min)
1. **Costs**: no budget means paid AI stays disabled; caps, kill switches, verified vs unverified costs.
2. **Management**: spend per learner and per verified skill, reuse share, backlog, retention.
3. **ERP sync**: with no ERP connected, upload an exported feed to preview creates, links and conflicts.

## Say plainly
- This pilot has not been verified with real AI providers, ERP, proctoring, SSO or production hosting.
- The attainment formula and rule thresholds are drafts for the course team to confirm.
