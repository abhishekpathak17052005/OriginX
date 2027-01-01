import { ChartNoAxesCombined, ExternalLink, ShieldAlert } from 'lucide-react';
import report from '../data/investigationReplayReport.json';

const percent = (n: number) => `${(n * 100).toFixed(1)}%`;
const prior = report.metrics.adaptive_top_two.overall;
const revised = report.metrics.coverage_aware_v2.overall;
const baseline = report.metrics.neutral_top_four.overall;
const rows = [
  ['Neutral top-four baseline', baseline],
  ['Phase 17 adaptive search', prior],
  ['Phase 18 coverage-aware search', revised],
] as const;

export function InvestigationValidationPanel() {
  return <section id="investigation-validation" aria-labelledby="investigation-validation-heading" className="ox-card p-5 space-y-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 id="investigation-validation-heading" className="flex items-center gap-2 font-semibold text-lg"><ChartNoAxesCombined size={19} className="text-blue-700"/> Recorded real-world research validation</h2>
        <p className="mt-1 text-sm text-slate-600">Replay of {report.eligible_cases} published AVeriTeC development claims against {report.unique_answer_passages.toLocaleString('en-IN')} curated answer passages. Local, noncommercial research; no live NewsAPI requests.</p></div>
      <span className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-900">Public development diagnostic, not blind</span>
    </div>
    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
      <div className="rounded-xl border p-3"><p className="text-xs text-slate-600">Case-attached answer hit rate</p><p className="mt-1 text-2xl font-bold tabular-nums">{percent(revised.final_hit)}</p><p className="text-xs text-slate-600">+{((revised.final_hit - prior.final_hit) * 100).toFixed(1)} percentage points vs Phase 17</p></div>
      <div className="rounded-xl border p-3"><p className="text-xs text-slate-600">No new passages in round 2</p><p className="mt-1 text-2xl font-bold tabular-nums">{percent(revised.no_novel_followup)}</p><p className="text-xs text-slate-600">Previously {percent(prior.no_novel_followup)} in this replay</p></div>
      <div className="rounded-xl border border-amber-200 bg-amber-50 p-3"><p className="text-xs text-amber-900">Cases with all parts unresolved</p><p className="mt-1 text-2xl font-bold text-amber-950 tabular-nums">{percent(revised.all_parts_insufficient)}</p><p className="text-xs text-amber-900">Open-domain reasoning remains blocked</p></div>
    </div>
    <div className="overflow-x-auto">
      <table className="w-full min-w-[590px] text-left text-sm">
        <caption className="text-left font-medium pb-2">Matched retrieval comparison · two searches, up to four retained passages per claim part</caption>
        <thead className="text-xs bg-slate-100 text-slate-600"><tr><th scope="col" className="p-2">Search policy</th><th scope="col" className="p-2">Final hit</th><th scope="col" className="p-2">Macro recall</th><th scope="col" className="p-2">No novel follow-up</th></tr></thead>
        <tbody>{rows.map(([label, m]) => <tr key={label} className="border-b border-slate-100"><th scope="row" className="p-2 font-medium">{label}</th><td className="p-2 tabular-nums">{percent(m.final_hit)}</td><td className="p-2 tabular-nums">{percent(m.final_recall)}</td><td className="p-2 tabular-nums">{percent(m.no_novel_followup)}</td></tr>)}</tbody>
      </table>
      <p className="text-xs text-slate-500 mt-2">Hit: at least one case-attached QA answer found. Macro recall: mean fraction of attached answers found. Other cases' relevance is unlabeled. The new policy matches the neutral baseline in this corpus; it is not superior to that baseline.</p>
    </div>
    <div className="flex gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950"><ShieldAlert className="shrink-0 mt-0.5" size={19}/><div className="space-y-1"><p className="font-semibold">Retrieval improved; reasoning did not pass the real-world coverage test.</p><p>When all case-attached answers were supplied directly, {report.attached_answer_diagnostic.candidate_counts.insufficient.toLocaleString('en-IN')}/{report.attached_answer_diagnostic.comparisons.toLocaleString('en-IN')} comparisons abstained. Existing developer-authored public excerpt checks matched {report.authored_excerpt_diagnostic.matches}/{report.authored_excerpt_diagnostic.cases} expected relations, but cannot establish independent accuracy. No automatic verdict or model promotion.</p></div></div>
    <p className="text-xs text-slate-500">The fixed BM25 replay approximates query expansion and does not reproduce live NewsAPI ranking. The v2 policy was revised after inspecting the development baseline; evaluate on new permissioned cases before claiming generalization.</p>
    <div className="flex flex-wrap gap-3 text-sm">
      <a href="https://fever.ai/dataset/averitec.html" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-blue-700 underline">AVeriTeC source <ExternalLink size={14}/></a>
      <a href="https://creativecommons.org/licenses/by-nc/4.0/" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-blue-700 underline">CC BY-NC 4.0 <ExternalLink size={14}/></a>
      <a href="https://github.com/abhishekpathak17052005/OriginX/blob/main/docs/INVESTIGATION_VALIDATION.md" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-blue-700 underline">Protocol and reproduction <ExternalLink size={14}/></a>
    </div>
  </section>;
}
