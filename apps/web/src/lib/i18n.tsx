"use client";
import { createContext, useContext } from "react";

// Telugu strings are a first draft awaiting local-language review (see STATUS.md).
const te: Record<string, string> = {
  Learn: "నేర్చుకోండి",
  Practice: "సాధన",
  "Ask Teacher": "ఉపాధ్యాయుడిని అడగండి",
  Progress: "పురోగతి",
  Revise: "పునశ్చరణ",
  "Study course": "కోర్సు చదవండి",
  "Sign in": "సైన్ ఇన్ చేయండి",
  "Sign out": "సైన్ అవుట్",
  "I didn't understand": "నాకు అర్థం కాలేదు",
  "Your courses": "మీ కోర్సులు",
  "Try again": "మళ్ళీ ప్రయత్నించండి",
  Loading: "లోడ్ అవుతోంది",
  Language: "భాష",
  "Next step": "తదుపరి దశ",
  Prerequisites: "ముందస్తు అవసరాలు",
  Unlocks: "తెరుచుకునేవి",
  "Start practice": "సాధన ప్రారంభించండి",
  "Open lesson": "పాఠం తెరవండి",
  "Check what I know": "నాకు తెలిసింది పరీక్షించండి",
  Review: "పునఃపరిశీలన",
  Submit: "సమర్పించండి",
  Hint: "సూచన",
  "Simpler explanation": "సరళమైన వివరణ",
  Example: "ఉదాహరణ",
  "Slower speech": "నెమ్మదిగా మాట్లాడు",
  "Ask a doubt": "సందేహం అడగండి",
};

export type Locale = "en" | "te";
export const LocaleCtx = createContext<{ locale: Locale; setLocale: (l: Locale) => void }>({ locale: "en", setLocale: () => {} });

export function useT() {
  const { locale } = useContext(LocaleCtx);
  return (s: string) => (locale === "te" ? te[s] ?? s : s);
}
