import { useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import type { CaseAnswer, CasePolicyEvidence, Language } from "../api/types";
import { Button, Card, inputClass } from "./ui";

const labels = {
  en: {
    title: "Ask about this case", ask: "Ask", language: "Answer language",
    note: "Only this case and its order. Unresolved questions may go to HQ for review.",
    choices: ["What is my case status?", "Which policy applies?", "What are my options?"],
    placeholder: "Ask about the status, policy or next steps",
    sent: "HQ review requested.", source: "Policy guidance below",
    denied: "This question is unavailable.", error: "Couldn’t check this case. Please try again.",
  },
  hi: {
    title: "इस केस के बारे में पूछें", ask: "पूछें", language: "जवाब की भाषा",
    note: "केवल इस केस और इसके ऑर्डर के लिए। अनसुलझे सवाल समीक्षा के लिए मुख्यालय भेजे जा सकते हैं।",
    choices: ["मेरे केस की स्थिति क्या है?", "कौन सी नीति लागू है?", "मेरे विकल्प क्या हैं?"],
    placeholder: "स्थिति, नीति या अगले कदम के बारे में पूछें",
    sent: "मुख्यालय से समीक्षा का अनुरोध किया गया है।", source: "नीचे नीति की जानकारी देखें",
    denied: "यह सवाल उपलब्ध नहीं है।", error: "केस की जाँच नहीं हो सकी। फिर कोशिश करें।",
  },
  "hi-Latn": {
    title: "Is case ke baare mein poochhein", ask: "Poochhein", language: "Jawab ki bhasha",
    note: "Sirf is case aur iske order ke liye. Agar jawab na mile toh sawal HQ ko bheja ja sakta hai.",
    choices: ["Mere case ka status kya hai?", "Kaunsi policy apply hoti hai?", "Mere options kya hain?"],
    placeholder: "Status, policy ya agle kadam ke baare mein poochhein",
    sent: "HQ ko review request bhej di gayi hai.", source: "Neeche policy ki jaankari dekhein",
    denied: "Yeh sawal uplabdh nahin hai.", error: "Case check nahin ho saka. Phir koshish karein.",
  },
};

type Props = {
  caseId: string;
  staff: boolean;
  language: Language;
  rechecking: boolean;
  onAnswer: (visible: boolean) => void;
  evidence?: CasePolicyEvidence | null;
};

export function CaseQuestions({ caseId, staff, language, rechecking, onAnswer, evidence }: Props) {
  const [locale, setLocale] = useState(language);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<CaseAnswer>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = useRef<AbortController>();
  const copy = labels[locale] ?? labels.en;
  // The POST triggers CHANGED_EVENT and a fresh case read. A citation is only
  // useful when the guidance rendered by that GET is still the same passage.
  const citation = answer?.policy_evidence;
  const mismatch = citation && (
    citation.state !== "available" || evidence?.state !== "available" ||
    citation.title !== evidence.title || citation.page !== evidence.page ||
    citation.excerpt !== evidence.excerpt || citation.staff_key !== evidence.staff_key ||
    citation.staff_version !== evidence.staff_version
  );

  useEffect(() => {
    onAnswer(!!answer);
    return () => onAnswer(false);
  }, [answer, onAnswer]);

  // A refresh is a read. Never replay a question that might have opened an HQ request.
  useEffect(() => {
    function clear() {
      pending.current?.abort();
      pending.current = undefined;
      setBusy(false);
      setAnswer(undefined);
      setError("");
    }
    window.addEventListener("focus", clear);
    document.addEventListener("visibilitychange", clear);
    return () => {
      pending.current?.abort();
      window.removeEventListener("focus", clear);
      document.removeEventListener("visibilitychange", clear);
    };
  }, []);

  function edit(value: string) {
    setQuestion(value);
    setAnswer(undefined);
    setError("");
  }

  async function ask() {
    if (!question.trim() || pending.current || rechecking) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError("");
    setAnswer(undefined);
    try {
      const result = await api.askCase(caseId, question.trim(), locale, controller.signal);
      if (!controller.signal.aborted) setAnswer(result);
    } catch (err) {
      if (!controller.signal.aborted) {
        setError(err instanceof ApiError && [403, 404].includes(err.status) ? copy.denied : copy.error);
      }
    } finally {
      if (pending.current === controller) {
        pending.current = undefined;
        setBusy(false);
      }
    }
  }

  return (
    <section aria-labelledby="case-question-title" lang={locale}>
      <Card className="space-y-3 p-4 text-sm text-foreground [overflow-wrap:anywhere] sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="case-question-title" className="font-montserrat font-semibold">{copy.title}</h2>
          <select
            className={inputClass + " !w-auto !py-1.5"}
            aria-label={copy.language} value={locale} disabled={busy}
            onChange={e => { setLocale(e.target.value as Language); edit(""); }}
          >
            <option value="en">English</option>
            <option value="hi">हिन्दी</option>
            <option value="hi-Latn">Hinglish</option>
          </select>
        </div>
        <p className="text-muted-foreground">{copy.note}</p>
        <div className="flex flex-wrap gap-2">
          {copy.choices.map(choice => (
            <button type="button" key={choice} disabled={busy} onClick={() => edit(choice)}
              className="rounded-full border border-border px-3 py-2 text-left text-xs hover:bg-muted aria-pressed:bg-muted"
              aria-pressed={question === choice}>{choice}</button>
          ))}
        </div>
        <form className="flex flex-col gap-2 sm:flex-row sm:items-center" onSubmit={e => { e.preventDefault(); void ask(); }}>
          <input className={inputClass + " min-w-0"} aria-label={copy.title} placeholder={copy.placeholder}
            value={question} maxLength={300} disabled={busy} autoComplete="off" onChange={e => edit(e.target.value)} />
          <Button type="submit" variant="soft" className="!h-10 shrink-0" loading={busy}
            disabled={!question.trim() || rechecking}>{copy.ask}</Button>
        </form>
        <div aria-live="polite" className="empty:hidden">
          {error && <p role="alert">{error}</p>}
          {!rechecking && mismatch && <p role="alert">{copy.error}</p>}
          {!rechecking && !mismatch && answer && (
            <div className="space-y-2 rounded-lg bg-muted p-3 leading-relaxed">
              <p>{answer.message}</p>
              {staff && answer.staff_context?.map(line => <p key={line}>{line}</p>)}
              {answer.policy_evidence?.state === "available" && (
                <a className="block underline" href="#policy-guidance-title">
                  {copy.source} · {answer.policy_evidence.title}
                  {answer.policy_evidence.page != null && ` · ${answer.policy_evidence.page}`}
                </a>
              )}
              {answer.review_requested && <p className="font-medium">{copy.sent}</p>}
            </div>
          )}
        </div>
      </Card>
    </section>
  );
}
