import type { CasePolicyEvidence, Language } from "../api/types";
import { Card } from "./ui";

const labels = {
  en: {
    title: "Policy guidance",
    page: "Page",
    note: "This passage explains the policy. Check the status above for the decision on your case.",
    blocked: "Policy guidance is unavailable. You can ask support to have the policy reviewed.",
  },
  hi: {
    title: "नीति की जानकारी",
    page: "पृष्ठ",
    note: "यह अंश नीति समझाता है। अपने मामले का फ़ैसला जानने के लिए ऊपर स्थिति देखें।",
    blocked: "नीति की जानकारी उपलब्ध नहीं है। आप सहायता टीम से नीति की समीक्षा करने का अनुरोध कर सकते हैं।",
  },
  "hi-Latn": {
    title: "Policy ki jaankari",
    page: "Panna",
    note: "Yeh hissa policy samjhata hai. Apne case ka faisla dekhne ke liye upar status dekhein.",
    blocked: "Policy ki jaankari abhi uplabdh nahin hai. Aap support team se policy ki jaanch ke liye keh sakte hain.",
  },
};

type Props = { evidence: CasePolicyEvidence; staff: boolean; language?: Language };

export function CasePolicyGuidance({ evidence, staff, language = "en" }: Props) {
  const copy = labels[staff ? "en" : language] ?? labels.en;
  const { state, title, page, excerpt } = evidence;
  const available = state === "available" && !!title?.trim();
  const passage = !!excerpt?.trim() && !!page && Number.isInteger(page) && page > 0;
  if (state !== "blocked" && (!available || (!staff && !passage))) return null;

  return (
    <section aria-labelledby="policy-guidance-title" aria-live="polite">
      <Card className="space-y-3 p-4 text-sm text-foreground [overflow-wrap:anywhere] sm:p-5">
        <h2 id="policy-guidance-title" className="font-montserrat font-semibold">{copy.title}</h2>
        {state === "blocked" ? (
          <p>{staff ? "Ask HQ to check the applicable policy before relying on it. Use the verified case status above." : copy.blocked}</p>
        ) : staff ? (
          <>
            <p className="font-medium">{title}</p>
            <p className="text-xs text-muted-foreground">
              {evidence.staff_version != null && <span className="mr-2">Version {evidence.staff_version}</span>}
              {page != null && <span className="mr-2">Page {page}</span>}
              <span className="font-mono">{evidence.staff_key}</span>
            </p>
            <p className="text-muted-foreground">Staff reference only. Use the verified case status above for the outcome.</p>
          </>
        ) : (
          <>
            <p className="font-medium">{title} · {copy.page} {page}</p>
            <blockquote className="whitespace-pre-wrap border-l-2 border-brand pl-3 leading-relaxed">{excerpt}</blockquote>
            <p className="text-muted-foreground">{copy.note}</p>
          </>
        )}
      </Card>
    </section>
  );
}
