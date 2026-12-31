import type { ReasoningLabel, ReasoningResult as Result } from '../services/api';

export const reasoningLabels: Record<ReasoningLabel, { label: string; color: string }> = {
  support_candidate: { label: 'Support candidate', color: 'border-emerald-200 bg-emerald-50 text-emerald-800' },
  contradiction_candidate: { label: 'Contradiction candidate', color: 'border-rose-200 bg-rose-50 text-rose-800' },
  insufficient: { label: 'Insufficient alignment', color: 'border-slate-200 bg-slate-50 text-slate-700' },
};

export function ReasoningResult({ result }: { result: Result }) {
  const { label, color } = reasoningLabels[result.label];
  const q = result.quantity_comparison;
  const context = result.contextual_alignment;
  return <div className="space-y-2">
    <div className="flex flex-wrap items-center gap-2">
      <span className={`rounded-full border px-2.5 py-1 text-xs font-medium ${color}`}>{label}</span>
      <span className="text-xs text-slate-500">{result.rule.replaceAll('_', ' ')}</span>
    </div>
    <p className="text-sm text-slate-600">{result.explanation}</p>
    {result.reporting !== 'unattributed' && <p className="text-xs text-slate-500">Attribution: {result.reporting.replaceAll('_', ' ')} (not independently verified)</p>}
    {result.baseline && result.baseline.label !== result.label && <p className="text-xs rounded-lg border border-blue-100 bg-blue-50 p-2 text-blue-800">Phase 7 baseline: {reasoningLabels[result.baseline.label].label} · {result.baseline.rule.replaceAll('_',' ')}. Contextual reasoning changed the candidate.</p>}
    {context && <div className="rounded-lg border bg-slate-50 p-3 space-y-2">
      <div className="flex items-center justify-between flex-wrap gap-1"><p className="text-xs font-medium text-slate-700">Typed context alignment</p><span className={`text-xs rounded px-2 py-1 ${context.scope_matches?'bg-emerald-100 text-emerald-800':'bg-amber-100 text-amber-800'}`}>{context.scope_matches?'Scope matches':'Scope differs'}</span></div>
      <div className="grid sm:grid-cols-2 gap-2">{([{name:'Claim',f:context.claim},{name:'Evidence',f:context.passage}]).map(({name,f})=><div key={name} className="min-w-0 rounded-md border bg-white p-2.5 text-xs space-y-1"><p className="font-semibold">{name} · {f.language.toUpperCase()}</p><p className="break-words">{f.subject} · {f.property.replaceAll('_',' ')}</p><p className="text-slate-600 break-words">{[f.target&&`target: ${f.target}`,f.time&&`time: ${f.time}`,f.purpose&&`purpose: ${f.purpose}`].filter(Boolean).join(' · ')||'Reference/time not supplied'} · {f.negated?'negated':'affirmative'}</p><p className="font-medium break-words">{f.measurement.surface}</p><p className="text-slate-500 break-words">{f.measurement.canonical_values.join(' / ')} {f.measurement.dimension.replaceAll('_',' ')}{f.measurement.has_rounded_alternative?(f.measurement.approximate_alternative?' · approximate alternate unit':' · reported alternate units'):''}</p></div>)}</div>
      <p className="text-xs text-slate-500">Scope alignment is based on bounded grammar; event identity and truth are unverified.</p>
    </div>}
    {q && !context && <div className="grid grid-cols-2 gap-2 rounded-lg border bg-slate-50 p-3">
      {([{ title: 'Claim', value: q.claim }, { title: 'Passage', value: q.passage }]).map(({title,value:v}) => <div key={title} className="min-w-0"><p className="text-xs text-slate-500">{title}</p><p className="font-semibold text-sm break-words mt-1">{v.surface}</p><p className="text-xs text-slate-500 break-words">{v.canonical_value} {v.dimension.replaceAll('_', ' ')}</p></div>)}
      <p className="col-span-2 text-xs text-slate-500">{q.equal ? 'Equivalent normalized value' : 'Different normalized value'} · remaining wording matches</p>
    </div>}
  </div>;
}
