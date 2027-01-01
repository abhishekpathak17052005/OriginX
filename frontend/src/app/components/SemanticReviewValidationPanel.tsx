import { BrainCircuit, ExternalLink, ShieldAlert } from 'lucide-react';
import report from '../data/investigationSemanticReport.json';

const attached = report.attached_answer_diagnostic;
const diagnostics = [
  ['XNLI English/Hindi', report.labeled_diagnostics.xnli_held_out.overall],
  ['NaN-NLI negation', report.labeled_diagnostics.nan_nli.overall],
  ['IndicXNLI translated Marathi', report.labeled_diagnostics.indic_mr.overall],
  ['Authored fictional contrasts', report.labeled_diagnostics.fictional_contrast.overall],
] as const;
type Metric = typeof diagnostics[number][1]['one_way'];
function LeadCell({m}: {m: Metric}) {
  return <td className="p-2 tabular-nums"><p className="font-medium">{m.directional_leads} leads</p><p className="text-xs text-slate-600">{m.wrong_directional} wrong · {m.contradiction_as_entailment} false support</p></td>;
}
export function SemanticReviewValidationPanel() {
  return <section aria-labelledby="semantic-validation-heading" className="ox-card p-5 space-y-4">
    <div className="flex flex-wrap justify-between gap-3 items-start"><div>
      <h2 id="semantic-validation-heading" className="flex items-center gap-2 font-semibold text-lg"><BrainCircuit size={19} className="text-blue-700"/> Recorded semantic reasoning evaluation</h2>
      <p className="text-sm text-slate-600 mt-1">Actual pinned-model CPU inference on previously evaluated public NLI selections and {attached.pairs.toLocaleString('en-IN')} case-attached AVeriTeC pairs. No model training or promotion.</p></div>
      <span className="text-xs font-medium rounded-lg border border-amber-200 bg-amber-50 text-amber-900 px-3 py-1.5">Decision policy remains blocked</span>
    </div>
    <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">{[
      ['Rule directions',attached.rule_directional],
      ['Model directional hypotheses',attached.one_way_directional],
      ['Scope-sensitive holds',attached.review_categories.scope_sensitive_model_review],
      ['Guarded reciprocal leads',attached.guarded_reciprocal],
    ].map(([label,value])=><div key={label} className="rounded-xl border p-3"><p className="text-xs text-slate-600">{label}</p><p className="text-2xl font-bold tabular-nums mt-1">{value}</p></div>)}</div>
    <p className="text-xs text-slate-600">{attached.cases_with_one_way_directional}/{attached.cases} cases had a model directional hypothesis; {attached.cases_with_guarded_reciprocal} cases had a guarded reciprocal lead. AVeriTeC case verdicts are not pair labels, so none of these leads establishes accuracy. {attached.forward_input_too_long} overlong inputs were not truncated.</p>
    <div className="overflow-x-auto"><table className="min-w-[680px] w-full text-left text-sm">
      <caption className="pb-2 font-medium text-left">Known labeled diagnostics · directional lead/error counts</caption>
      <thead className="text-xs bg-slate-100 text-slate-600"><tr><th scope="col" className="p-2">Dataset (pairs)</th><th scope="col" className="p-2">One way</th><th scope="col" className="p-2">Reciprocal only</th><th scope="col" className="p-2">Reciprocal + scope hold</th></tr></thead>
      <tbody>{diagnostics.map(([label,result])=><tr key={label} className="border-b border-slate-100"><th scope="row" className="p-2 font-medium">{label} ({result.one_way.pairs})</th><LeadCell m={result.one_way}/><LeadCell m={result.reciprocal_only}/><LeadCell m={result.guarded_reciprocal}/></tr>)}</tbody>
    </table><p className="text-xs text-slate-500 mt-2">False support: a gold contradiction predicted as entailment. Directional leads are not automatic decisions. Fewer wrong leads can simply reflect lower coverage.</p></div>
    <div className="flex gap-2 rounded-lg border border-amber-200 bg-amber-50 text-amber-950 p-3 text-sm"><ShieldAlert size={19} className="shrink-0 mt-0.5"/><p>Reciprocal filtering alone still produced {report.labeled_diagnostics.nan_nli.overall.reciprocal_only.wrong_directional} wrong directions on NaN-NLI. Scope holds reduced this to zero by retaining only one directional lead out of {report.labeled_diagnostics.nan_nli.overall.one_way.pairs}. This is negligible coverage, not perfect accuracy. Other diagnostics still have errors; all model results require human review.</p></div>
    <p className="text-xs text-slate-500">Rules and raw model predictions stay distinct. The finite marker heuristic was revised after the initial diagnostic; this report is not a blind evaluation. The experimental adapter remains unpromoted.</p>
    <a href="https://github.com/abhishekpathak17052005/OriginX/blob/main/docs/INVESTIGATION_SEMANTIC_REVIEW.md" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm text-blue-700 underline">Protocol, deployment boundaries & reproduction <ExternalLink size={14}/></a>
  </section>;
}
