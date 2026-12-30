import type { ReasoningLabel, ReasoningResult as Result } from '../services/api';

export const reasoningLabels: Record<ReasoningLabel, { label: string; color: string }> = {
  support_candidate: { label: 'Support candidate', color: 'border-emerald-200 bg-emerald-50 text-emerald-800' },
  contradiction_candidate: { label: 'Contradiction candidate', color: 'border-rose-200 bg-rose-50 text-rose-800' },
  insufficient: { label: 'Insufficient alignment', color: 'border-slate-200 bg-slate-50 text-slate-700' },
};

export function ReasoningResult({ result }: { result: Result }) {
  const { label, color } = reasoningLabels[result.label];
  const q = result.quantity_comparison;
  return <div className="space-y-2">
    <div className="flex flex-wrap items-center gap-2">
      <span className={`rounded-full border px-2.5 py-1 text-xs font-medium ${color}`}>{label}</span>
      <span className="text-xs text-slate-500">{result.rule.replaceAll('_', ' ')}</span>
    </div>
    <p className="text-sm text-slate-600">{result.explanation}</p>
    {result.reporting !== 'unattributed' && <p className="text-xs text-slate-500">Attribution: {result.reporting.replaceAll('_', ' ')} (not independently verified)</p>}
    {q && <div className="grid grid-cols-2 gap-2 rounded-lg border bg-slate-50 p-3">
      {([{ title: 'Claim', value: q.claim }, { title: 'Passage', value: q.passage }]).map(({title,value:v}) => <div key={title} className="min-w-0"><p className="text-xs text-slate-500">{title}</p><p className="font-semibold text-sm break-words mt-1">{v.surface}</p><p className="text-xs text-slate-500 break-words">{v.canonical_value} {v.dimension.replaceAll('_', ' ')}</p></div>)}
      <p className="col-span-2 text-xs text-slate-500">{q.equal ? 'Equivalent normalized value' : 'Different normalized value'} · remaining wording matches</p>
    </div>}
  </div>;
}
