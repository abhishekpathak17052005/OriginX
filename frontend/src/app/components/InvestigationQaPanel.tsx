import { ShieldCheck, ShieldAlert, ExternalLink } from 'lucide-react';
import report from '../data/investigationHttpQaReport.json';

const routeNames = {
  public_reasoning: 'Contextual reasoning',
  public_investigation: 'Investigation agent',
  public_provenance: 'Source provenance',
  public_frozen_review: 'Pinned semantic review',
} as const;
const real = report.public_replay;
const model = report.frozen_review;
const nonSuccess = Object.entries(report.expected_status_counts).filter(([code])=>!code.startsWith('2')).reduce((sum,[,n])=>sum+n,0);

export function InvestigationQaPanel() {
  return <section className="ox-card p-5 space-y-4" aria-labelledby="qa-investigation-heading">
    <div className="flex flex-wrap justify-between gap-3 items-start">
      <div><h2 id="qa-investigation-heading" className="flex items-center gap-2 font-semibold text-lg"><ShieldCheck size={20} className="text-blue-700"/> Recorded end-to-end HTTP QA</h2>
        <p className="text-sm text-slate-600 mt-1">Actual isolated Uvicorn requests with a disposable SQLite workspace. No production data, live provider calls or browser-rendering claims.</p></div>
      <span className="rounded-lg border border-emerald-200 bg-emerald-50 text-emerald-900 text-xs font-medium px-3 py-1.5">HTTP contracts passed</span>
    </div>
    <div className="grid sm:grid-cols-3 gap-3">
      <div className="rounded-xl border p-3"><p className="text-xs text-slate-600">Checked HTTP responses</p><p className="text-2xl font-bold mt-1 tabular-nums">{report.measured_requests}/{report.measured_requests}</p><p className="text-xs text-slate-500">{nonSuccess} expected safe rejections</p></div>
      <div className="rounded-xl border p-3"><p className="text-xs text-slate-600">Public source research cases</p><p className="text-2xl font-bold mt-1 tabular-nums">{real.cases}</p><p className="text-xs text-slate-500">{real.india_location_as_supplied} India-tagged; English, previously exposed</p></div>
      <div className="rounded-xl border border-amber-200 bg-amber-50 p-3"><p className="text-xs text-amber-900">Rule-based unresolved cases</p><p className="text-2xl font-bold mt-1 text-amber-950 tabular-nums">{real.investigation_states.insufficient}/{real.cases}</p><p className="text-xs text-amber-900">No independent accuracy estimate</p></div>
    </div>
    <div className="overflow-x-auto"><table className="w-full min-w-[510px] text-left text-sm">
      <caption className="text-left font-medium pb-2">Measured local sequential request timings</caption>
      <thead className="bg-slate-100 text-xs text-slate-600"><tr><th scope="col" className="p-2">Workflow</th><th scope="col" className="p-2">Requests</th><th scope="col" className="p-2">Median</th><th scope="col" className="p-2">p95</th></tr></thead>
      <tbody>{(Object.keys(routeNames) as (keyof typeof routeNames)[]).map(key=>{const m=report.request_groups[key];return <tr key={key} className="border-b border-slate-100"><th scope="row" className="p-2 font-medium">{routeNames[key]}</th><td className="p-2">{m.requests}</td><td className="p-2 tabular-nums">{m.median_ms.toFixed(1)} ms</td><td className="p-2 tabular-nums">{m.p95_ms_nearest_rank.toFixed(1)} ms</td></tr>})}</tbody>
    </table><p className="text-xs text-slate-500 mt-2">Nearest-rank p95; model timing includes the cold load among the measured requests. Not a production SLA or load test.</p></div>
    <div className="grid sm:grid-cols-2 gap-3 text-sm">
      <div className="border rounded-xl p-3"><h3 className="font-medium">Private case safeguards verified</h3><ul className="list-disc pl-5 space-y-1 mt-1 text-slate-600"><li>Cross-account reads and mutations refused.</li><li>Corrupted saved document snapshots refused on read and re-analysis.</li><li>Stale versions, closed cases, report invalidation, deletion and logout checked.</li></ul></div>
      <div className="rounded-xl border border-amber-200 bg-amber-50 p-3"><h3 className="font-medium text-amber-950">Pinned local review · {model.completed_pairs}/{model.pairs} completed</h3><p className="text-amber-900 mt-1">{model.raw_gate_predictions.abstained_or_unscored} abstained or unscored, {model.raw_gate_predictions.neutral} neutral, {model.directional_forward} directional forward prediction, {model.reciprocal_review_leads} reciprocal leads. No directional verdict promoted.</p></div>
    </div>
    <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 text-amber-950 p-3 text-sm"><ShieldAlert size={19} className="shrink-0 mt-0.5"/><p>All {real.cross_route_rule_agreement} cross-route comparisons agreed, but every whole-pair rule result was insufficient. All {real.provenance_passage_counts.passages_returned} returned source excerpts were insufficient too. Agreement and successful HTTP calls are not factual accuracy. Independent pair labels, live retrieval and browser interaction remain unverified.</p></div>
    <a className="inline-flex gap-1 items-center text-sm text-blue-700 underline" href="https://github.com/abhishekpathak17052005/OriginX/blob/main/docs/INVESTIGATION_HTTP_QA.md" target="_blank" rel="noreferrer">Reproduce the HTTP QA and inspect limitations <ExternalLink size={14}/></a>
  </section>;
}
