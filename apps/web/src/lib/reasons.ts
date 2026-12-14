/** Plain-English wording for rule-engine reason codes. */
export const REASON: Record<string, string> = {
  controlled_assessment: "Tutoring pauses during a controlled test.",
  help_requested: "You asked for help, so here is a different way in.",
  recall_due: "It is time to recall this so it stays with you.",
  prerequisite_gap: "Your answers show a gap in something this builds on. Fix that first, then come back.",
  prerequisite_unassessed: "We have no evidence yet on something this builds on. A quick check will tell.",
  prerequisite_stale: "Your evidence on something this builds on is old. A short review refreshes it.",
  mastery_provisional: "You met the target with independent answers, including a new context. A later recall confirms it.",
  mastery_retained: "You met the target and recalled it later. Well kept.",
  repeated_remediation: "Two different approaches have not settled it yet. Your teacher can help; practice stays open.",
  three_errors: "Three misses in a row usually point to an earlier idea. Let's check it.",
  two_errors: "Two misses: try the same idea another way.",
  one_error: "One miss: a hint and a similar example usually help.",
  no_evidence: "No answers yet on this concept.",
  weak_application: "You know the ideas, but using them on real data needs more practice.",
  needs_transfer: "Show it once more in a different situation.",
  build_evidence: "Keep practising to build evidence at the target level.",
  diag_gap_earliest: "The check found this is where the gap starts.",
  diag_gap: "The check found a gap here.",
  diag_mixed: "The check showed this partly.",
  diag_correct: "The check showed this.",
  diag_prior_confirmed: "The check confirmed what you learned earlier.",
};
export const reason = (code: string) => REASON[code] ?? (code.startsWith("missing_") ? `No evidence yet on ${code.slice(8).replace("_", " ")} for this concept.` : code);

export const ACTION_TEXT: Record<string, string> = {
  hold: "Wait for results", alternative: "Try another way", review: "Review", remediate: "Fix the earlier gap", probe: "Quick check",
  advance: "Move on", faculty_support: "Ask your teacher", hint: "Use a hint", practice: "Practise", practice_transfer: "Practise in a new context",
  support: "Get support", learn: "Learn",
};
