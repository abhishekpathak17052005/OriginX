import { ClipboardCheck, ShieldAlert, ExternalLink } from 'lucide-react';
import corpus from '../data/releaseCorpusAuditReport.json';
import diagnostic from '../data/releasePublicDiagnosticReport.json';

const langs = [['English','en'],['Hindi','hi'],['Marathi (translated)','mr']] as const;
const totalGoal = 3 * 3 * (corpus.minima.calibration_pairs_per_language_label + corpus.minima.heldout_pairs_per_language_label);
const percent = (n: number | null) => n === null ? 'No directional decisions' : `${(n*100).toFixed(1)}%`;
export function ModelReleaseGatePanel() {
  return <section className="ox-card p-5 space-y-4" aria-labelledby="release-gate-heading">
    <div className="flex flex-wrap justify-between gap-3 items-start"><div>
      <h2 id="release-gate-heading" className="flex items-center gap-2 font-semibold text-lg"><ClipboardCheck size={19} className="text-blue-700"/> Model release gate</h2>
      <p className="text-sm text-slate-600 mt-1">Recorded private corpus intake and fresh-sample public diagnostic. A passing research screen would still require manual release review.</p></div>
      <span className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-900">Release blocked · human data missing</span>
    </div>
    <div className="grid sm:grid-cols-3 gap-3">
      <div className="rounded-xl border p-3"><p className="text-xs text-slate-600">Fresh self-attested reviewed pairs</p><p className="font-bold text-2xl mt-1 tabular-nums">{corpus.self_attested_reviewed_rows}/{totalGoal.toLocaleString('en-IN')}</p><p className="text-xs text-slate-600">Calibration + heldout minimum</p></div>
      <div className="rounded-xl border p-3"><p className="text-xs text-slate-600">Known OriginX v1 exposure</p><p className="font-bold text-2xl mt-1">{corpus.known_v1_exposure_rows}</p><p className="text-xs text-slate-600">Excluded from fresh benchmark</p></div>
      <div className="rounded-xl border p-3"><p className="text-xs text-slate-600">Newly selected public diagnostic pairs</p><p className="font-bold text-2xl mt-1">{Object.values(diagnostic.rows).reduce((a,b)=>a+b,0)}</p><p className="text-xs text-slate-600">Both local model artifacts tested</p></div>
    </div>
    <div className="overflow-x-auto"><table className="w-full min-w-[780px] text-left text-sm">
      <caption className="text-left font-medium pb-2">Public diagnostic · distinct prior-sample exclusion and language-specific calibration</caption>
      <thead className="text-xs text-slate-600 bg-slate-100"><tr><th scope="col" className="p-2">Language / model</th><th scope="col" className="p-2">Top-1 correct</th><th scope="col" className="p-2">Macro F1</th><th scope="col" className="p-2">Gated precision</th><th scope="col" className="p-2">Decision coverage</th><th scope="col" className="p-2">Screen</th></tr></thead>
      <tbody>{langs.flatMap(([label,lang])=>(['frozen','adapted'] as const).map(model=>{
        const r=diagnostic.models[model][lang], m=r.metrics;
        return <tr key={lang+model} className="border-b border-slate-100"><th scope="row" className="p-2 font-medium">{label} · {model}</th><td className="p-2 tabular-nums">{m.top1_correct}/{r.heldout_pairs}</td><td className="p-2 tabular-nums">{m.top1_macro_f1.toFixed(3)}</td><td className="p-2 tabular-nums">{percent(m.gated_directional_precision)}</td><td className="p-2 tabular-nums">{percent(m.gated_decision_coverage)}</td><td className="p-2 text-amber-900 font-medium">{r.passes_metrics?'Passed':'Failed'}</td></tr>;
      }))}</tbody>
    </table></div>
    <div className="flex gap-2 rounded-lg border border-amber-200 bg-amber-50 text-amber-950 p-3 text-sm"><ShieldAlert size={19} className="mt-0.5 shrink-0"/><p>Neither model passed the fixed metric screen in any language. Public NLI labels and machine-translated Marathi cannot substitute for a private, independently reviewed misinformation holdout. Zero decision coverage does not mean zero mistakes in real-world use. Current model output remains review-only.</p></div>
    <details className="rounded-lg border p-3"><summary className="cursor-pointer font-medium text-sm">Required private release checks</summary><ul className="list-disc pl-5 mt-2 space-y-1 text-sm text-slate-600">
      <li>Two distinct self-attesting reviewers per pair, third reviewer for contested cases, verified source and language fidelity.</li>
      <li>Event, translated-family, source URL, exact and near-text separation from known exposure and other partitions.</li>
      <li>At least {corpus.minima.calibration_pairs_per_language_label} calibration and {corpus.minima.heldout_pairs_per_language_label} heldout pairs per language and relation, plus event diversity minima.</li>
      <li>Per-language directional precision ≥ {percent(diagnostic.method.thresholds.minimum_directional_precision)}, correct directional recall ≥ {percent(diagnostic.method.thresholds.minimum_correct_directional_recall)}, macro F1 ≥ {diagnostic.method.thresholds.minimum_top1_macro_f1.toFixed(2)}, decision coverage ≥ {percent(diagnostic.method.thresholds.minimum_decision_coverage)}, false support rate ≤ {percent(diagnostic.method.thresholds.maximum_contradiction_as_entailment_rate)}, ECE ≤ {diagnostic.method.thresholds.maximum_ece.toFixed(2)} and sufficient scored inputs.</li>
      <li>Frozen corpus, candidate inventory and thresholds; no regression on known labeled diagnostics. Manual approval is still required.</li>
    </ul></details>
    <p className="text-xs text-slate-500">Recorded audit, not live reviewer status. The tool verifies structure and declared provenance, not real reviewer identity, legal permissions or complete model-training exposure.</p>
    <a href="https://github.com/abhishekpathak17052005/OriginX/blob/main/docs/MODEL_RELEASE_GATE.md" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm text-blue-700 underline">Private corpus schema, seal protocol and results <ExternalLink size={14}/></a>
  </section>;
}
