import { useState } from 'react';
import { BrainCircuit, Loader2, ShieldAlert, Download } from 'lucide-react';
import { runInvestigationSemanticReview, type InvestigationAgentReport, type SemanticReviewReport, type SemanticModelDirection } from '../services/api';

const categoryLabels: Record<string, string> = {
  scope_mismatch_review: 'Typed scope mismatch — review',
  scope_sensitive_model_review: 'Scope-sensitive model hypothesis — manual review',
  rule_model_disagreement: 'Rule/model disagreement — review',
  reciprocal_rule_agreement: 'Reciprocal model and rule agreement',
  reciprocal_model_only_review: 'Reciprocal model-only review lead',
  one_way_rule_agreement: 'One-way model and rule agreement',
  one_way_model_only_review: 'One-way model-only lead',
  model_neutral: 'Model neutral — no direction',
  model_abstained: 'Model abstained',
  input_too_long: 'Input exceeds model token limit',
};
function modelLabel(result: SemanticModelDirection | null) {
  if (!result) return 'Not run';
  if (result.status === 'input_too_long') return 'Too long — not truncated';
  return result.prediction ? result.prediction.replaceAll('_', ' ') : 'Abstained';
}
function ModelDirection({label, result}: {label: string; result: SemanticModelDirection | null}) {
  return <div className="rounded-lg border p-3 space-y-1"><p className="text-xs text-slate-500">{label}</p>
    <p className="text-sm font-semibold capitalize">{modelLabel(result)}</p>
    {result?.scores && <p className="text-xs text-slate-600 break-words">{Object.entries(result.scores).map(([k,v])=>`${k}: ${v.toFixed(3)}`).join(' · ')}</p>}
  </div>;
}

export function InvestigationSemanticReviewPanel({investigation}: {investigation: InvestigationAgentReport}) {
  const [report, setReport] = useState<SemanticReviewReport>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function run() {
    setBusy(true); setReport(undefined); setError('');
    try { setReport(await runInvestigationSemanticReview(investigation.claim, investigation.evidence.map(e=>e.text))); }
    catch(e) { setError(e instanceof Error ? e.message : 'Local review could not complete.'); }
    finally { setBusy(false); }
  }
  function download() {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify({investigation, semantic_review: report}, null, 2)], {type: 'application/json'}));
    const a = document.createElement('a'); a.href = url; a.download = 'originx-investigation-with-semantic-review.json'; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const actionable = report?.rows.filter(r=>r.forward.prediction === 'entailment' || r.forward.prediction === 'contradiction') || [];
  const otherRows = report?.rows.filter(r=>!actionable.includes(r)) || [];
  function renderRow(row: SemanticReviewReport['rows'][number]) {
    const claim = investigation.parts.find(p=>p.id===row.part_id);
    const evidence = investigation.evidence.find(e=>e.id===row.evidence_id);
    const priority = ['scope_mismatch_review','rule_model_disagreement','scope_sensitive_model_review'].includes(row.review_category);
    return <article key={`${row.part_id}-${row.evidence_id}`} className="rounded-xl border p-3 space-y-3">
      <div className="flex flex-wrap items-center gap-2"><span className="text-xs font-medium text-slate-600">{row.part_id} · {row.evidence_id}</span><span className={`rounded-md border px-2 py-1 text-xs font-medium ${priority?'border-amber-200 text-amber-900 bg-amber-50':'border-blue-200 text-blue-900 bg-blue-50'}`}>{categoryLabels[row.review_category] || row.review_category}</span></div>
      <div className="text-sm space-y-1"><p className="font-medium break-words">{claim?.text}</p><p className="text-slate-600 break-words">{evidence?.text}</p><a href={`#agent-${row.evidence_id}`} className="text-blue-700 underline text-xs">Inspect exact source observations</a></div>
      {!!row.scope_markers?.length && <p className="text-xs text-amber-800">Scope cautions: {row.scope_markers.map(marker=>marker.replaceAll("_"," ")).join(" · ")}</p>}
      <p className="text-xs text-slate-600">Contextual rule: {row.rule_label.replaceAll('_',' ')} · {row.rule.replaceAll('_',' ')}</p>
      <div className="grid sm:grid-cols-2 gap-2"><ModelDirection label="Evidence → claim" result={row.forward}/><ModelDirection label="Claim → evidence (diagnostic)" result={row.reverse}/></div>
    </article>;
  }
  return <section className="ox-card p-5 space-y-4" aria-labelledby="semantic-review-heading">
    <div className="flex flex-wrap justify-between items-start gap-3"><div><h2 className="flex items-center gap-2 font-semibold text-lg" id="semantic-review-heading"><BrainCircuit size={19} className="text-blue-700"/> Local semantic second opinion</h2><p className="text-sm text-slate-600 mt-1">Explicitly compare up to 12 claim–passage pairs using the pinned frozen NLI model. The original findings, search trace and evidence remain unchanged.</p></div>
      <button className="primary-button" disabled={busy || !investigation.evidence.length} onClick={()=>void run()}>{busy?<Loader2 size={16} className="animate-spin"/>:<BrainCircuit size={16}/>} Run local semantic review</button></div>
    <p className="text-xs text-slate-500">This sends the claim and exact passages to the OriginX backend for local CPU inference, not to NewsAPI or an external AI provider. A reviewed frozen model must be provisioned. No model runs automatically.</p>
    {!investigation.evidence.length && <p className="text-sm text-slate-600">Add or retrieve evidence before running semantic review.</p>}
    {busy && <p role="status" className="text-sm text-slate-600">Comparing selected passages with the local model…</p>}
    {error && <p role="alert" className="rounded-lg bg-red-50 text-red-800 p-3 text-sm">{error} Your investigation remains available.</p>}
    {report?.status === 'unavailable' && <p role="status" className="rounded-lg bg-amber-50 border border-amber-200 text-amber-900 p-3 text-sm">{report.message} Set EVIDENCE_NLI_MODEL_DIR to the reviewed frozen model directory on the backend and retry.</p>}
    {report?.status === 'completed' && <>
      <div className="flex gap-2 items-start p-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-950 text-sm"><ShieldAlert size={18} className="shrink-0"/> Model scores are uncalibrated. Reciprocal agreement can still be wrong; a one-way result may reflect legitimate asymmetric entailment. These are review leads, never factual decisions.</div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2">{[
        ['Compared pairs', `${report.completed_pairs}/${report.total_pairs}`],
        ['Forward directions',report.directional_forward ?? 0],
        ['Reciprocal review leads',report.reciprocal_review_leads ?? 0],
        ['Not selected',report.unselected_pairs],
      ].map(([label,value])=><div key={label} className="rounded-lg border p-3"><p className="text-xs text-slate-600">{label}</p><p className="mt-1 font-bold text-xl">{value}</p></div>)}</div>
      <div className="flex justify-between gap-2 items-center flex-wrap"><p className="text-xs text-slate-500 break-words">{report.model} · {report.revision.slice(0,12)}</p><button onClick={download} className="rounded-lg border px-3 py-2 flex gap-2 items-center text-sm"><Download size={16}/> Export combined report</button></div>
      {!!actionable.length && <div className="space-y-3"><h3 className="font-medium">Directional hypotheses requiring human review</h3>{[...actionable].sort((a,b)=>Number(['scope_mismatch_review','rule_model_disagreement','scope_sensitive_model_review'].includes(b.review_category))-Number(['scope_mismatch_review','rule_model_disagreement','scope_sensitive_model_review'].includes(a.review_category))).map(renderRow)}</div>}
      {!!otherRows.length && <details className="rounded-lg border p-3"><summary className="cursor-pointer text-sm font-medium">{otherRows.length} non-directional or unscorable comparisons</summary><div className="space-y-2 mt-3">{otherRows.map(renderRow)}</div></details>}
      <details className="rounded-lg border p-3"><summary className="cursor-pointer text-sm font-medium">Review limitations</summary><ul className="list-disc pl-5 text-sm text-slate-600 space-y-1 mt-2">{report.limitations.map(item=><li key={item}>{item}</li>)}</ul></details>
    </>}
  </section>;
}
