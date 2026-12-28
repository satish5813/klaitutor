/** Demo mode hides the model's name and spend. Set NEXT_PUBLIC_SLM_DETAIL=1 to show them. The "AI-written, not checked by a teacher" notice always stays. */
export const SLM_DETAIL = process.env.NEXT_PUBLIC_SLM_DETAIL === "1";
export const TUTOR = SLM_DETAIL ? "The SLM" : "The AI tutor";
export const TUTOR_LC = SLM_DETAIL ? "the SLM" : "the AI tutor";
