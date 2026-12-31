import { useState } from 'react';
import { BarChart3, Download, ShieldAlert } from 'lucide-react';
import report from '../data/nliValidationReport.json';

const labels = ['entailment', 'contradiction', 'neutral'] as const;
const predictions = [...labels, 'unresolved'] as const;
const percent = (value: number | null) => value === null ? '—' : `${(value * 100).toFixed(1)}%`;
const fixed = (value: number) => value.toFixed(3);

export function NliValidationPanel() {
  const [dataset, setDataset] = useState<'xnli_held_out' | 'nan_nli' | 'indic_mr'>('xnli_held_out');
  const [matrixMode, setMatrixMode] = useState<'neural_runtime_gate' | 'neural_top1'>('neural_runtime_gate');
  const group = report[dataset];
  const top = group.neural_top1.overall;
  const gated = group.neural_runtime_gate.overall;
  const experiment = group.experimental_calibrated_gate?.overall;
  const matrix = group[matrixMode].overall.confusion_matrix;
  const source = dataset === 'xnli_held_out' ? report.datasets.xnli_test.source : dataset === 'nan_nli' ? report.datasets.nan_nli.source : report.datasets.indic_mr.source;
  const methodRows = [
    ['Legacy rules', group.baseline.overall],
    ['Contextual rules', group.contextual.overall],
    ['Neural top-1 (no abstention gate)', top],
    ['Neural runtime gate', gated],
    ...(experiment ? [['Calibrated gate (experiment)', experiment] as const] : []),
    ['Directional agreement only (experiment)', group.experimental_directional_agreement.overall],
  ] as const;

  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'originx-nli-validation.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <section aria-labelledby="nli-validation-heading" className="ox-card p-5 space-y-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h2 id="nli-validation-heading" className="flex items-center gap-2 font-semibold"><BarChart3 size={19} className="text-blue-700"/> Recorded model evaluation</h2>
        <p className="mt-1 text-sm text-slate-600">Real local model inference on public sentence-relation benchmarks. This recorded run does not indicate whether a model is configured on this server.</p>
      </div>
      <button onClick={download} className="flex items-center gap-2 rounded-lg border px-3 py-2 text-sm"><Download size={16}/> Download aggregate report</button>
    </div>
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Evaluation dataset">
      {([['xnli_held_out', 'XNLI · English & Hindi'], ['nan_nli', 'NaN-NLI · negation stress test'], ['indic_mr', 'IndicXNLI · Marathi translation']] as const).map(([key, name]) =>
        <button key={key} onClick={() => setDataset(key)} aria-pressed={dataset === key} className={`rounded-lg border px-3 py-2 text-sm ${dataset === key ? 'bg-blue-50 border-blue-400 text-blue-800' : 'bg-white text-slate-700'}`}>{name}</button>)}
      <a href={source} target="_blank" rel="noreferrer" className="ml-auto text-sm text-blue-700 underline">Dataset source</a>
    </div>
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <div className="rounded-xl border p-3">
        <p className="text-xs text-slate-600">Evaluated pairs</p>
        <p className="mt-1 text-2xl font-bold">{group.pairs}</p>
        <p className="text-xs text-slate-500">{dataset === 'xnli_held_out' ? 'Grouped, held-out subset' : dataset === 'nan_nli' ? 'Complete external test suite' : 'Stratified translated diagnostic'}</p>
      </div>
      <div className="rounded-xl border p-3">
        <p className="text-xs text-slate-600">Neural top-1 accuracy</p>
        <p className="mt-1 text-2xl font-bold">{percent(top.accuracy_counting_unresolved_as_incorrect)}</p>
        <p className="text-xs text-slate-500">{top.correct}/{top.total} correct</p>
      </div>
      <div className="rounded-xl border p-3">
        <p className="text-xs text-slate-600">Runtime gate coverage</p>
        <p className="mt-1 text-2xl font-bold">{percent(gated.coverage)}</p>
        <p className="text-xs text-slate-500">{gated.unresolved} unresolved</p>
      </div>
      <div className="rounded-xl border border-amber-200 bg-amber-50 p-3">
        <p className="text-xs text-amber-900">Wrong directional predictions</p>
        <p className="mt-1 text-2xl font-bold text-amber-950">{gated.directional.incorrect}</p>
        <p className="text-xs text-amber-900">of {gated.directional.predictions} gated support/contradiction predictions</p>
      </div>
    </div>
    <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950 flex gap-2">
      <ShieldAlert size={19} className="shrink-0 mt-0.5"/>
      <p>High confidence is not proof. The contextual grammar abstained on {group.contextual.overall.unresolved}/{group.pairs} pairs; the neural classifier produced {gated.directional.incorrect} incorrect directional predictions even after gating. Do not use either engine as a fact verdict.</p>
    </div>
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-sm text-left">
        <caption className="text-left font-medium pb-2">Accuracy, coverage and errors by method</caption>
        <thead className="bg-slate-100 text-xs text-slate-600"><tr>
          <th scope="col" className="p-2">Method</th><th scope="col" className="p-2">Accuracy (all)</th>
          <th scope="col" className="p-2">Coverage</th><th scope="col" className="p-2">Accuracy when decided</th>
          <th scope="col" className="p-2">Macro F1</th><th scope="col" className="p-2">Wrong directional</th>
        </tr></thead>
        <tbody>{methodRows.map(([name, m])=><tr className="border-b border-slate-100" key={name}>
          <th scope="row" className="font-medium p-2">{name}</th>
          <td className="p-2">{percent(m.accuracy_counting_unresolved_as_incorrect)}</td>
          <td className="p-2">{percent(m.coverage)}</td><td className="p-2">{percent(m.accuracy_when_decided)}</td>
          <td className="p-2">{fixed(m.macro_f1)}</td><td className="p-2">{m.directional.incorrect}/{m.directional.predictions}</td>
        </tr>)}</tbody>
      </table>
      <p className="text-xs text-slate-500 mt-2">Unresolved predictions count as incorrect for overall accuracy, never as neutral. Macro F1 uses all three gold labels. Zero directional predictions does not demonstrate correctness.</p>
    </div>
    <details className="rounded-lg border p-3 space-y-3">
      <summary className="font-medium cursor-pointer">Confusion matrix and language breakdown</summary>
      <div className="flex gap-2 items-center">
        <label className="text-sm" htmlFor="validation-matrix">Predictions</label>
        <select id="validation-matrix" className="rounded-lg border bg-white p-2 text-sm" value={matrixMode} onChange={e=>setMatrixMode(e.target.value as typeof matrixMode)}>
          <option value="neural_runtime_gate">Runtime gate</option><option value="neural_top1">Ungated top-1</option>
        </select>
      </div>
      <div className="overflow-x-auto"><table className="w-full min-w-[420px] text-sm text-center">
        <caption className="text-xs text-left text-slate-500 pb-2">Rows: gold label · Columns: predicted label</caption>
        <thead><tr><th scope="col" className="p-2 text-left">Gold</th>{predictions.map(p=><th scope="col" key={p} className="p-2 capitalize">{p}</th>)}</tr></thead>
        <tbody>{labels.map(gold=><tr key={gold}><th scope="row" className="p-2 text-left capitalize border">{gold}</th>{predictions.map(pred=><td key={pred} className={`border p-2 tabular-nums ${gold === pred ? 'bg-emerald-50 text-emerald-900' : pred === 'unresolved' ? 'bg-slate-100' : 'bg-white'}`}>{matrix[gold][pred]}</td>)}</tr>)}</tbody>
      </table></div>
      <div className="grid sm:grid-cols-2 gap-2">{Object.entries(group.neural_top1.by_language).map(([lang, m])=><div className="rounded-lg border p-3" key={lang}><p className="font-medium text-sm">{lang === 'en' ? 'English' : lang === 'hi' ? 'Hindi' : 'Marathi (translated)'}</p><p className="text-sm">{m.correct}/{m.total} correct · {percent(m.accuracy_counting_unresolved_as_incorrect)} top-1 accuracy · F1 {fixed(m.macro_f1)}</p></div>)}</div>
    </details>
    <details className="rounded-lg border p-3 space-y-3">
      <summary className="font-medium cursor-pointer">Confidence calibration and performance</summary>
      {dataset === 'indic_mr' ? <p className="text-sm text-slate-600">{report.datasets.indic_mr.scope}</p> : <p className="text-sm text-slate-600">Temperature {report.temperature.value.toFixed(2)} was fitted on a separate {report.xnli_calibration.pairs}-pair calibration subset. It is not deployed; the unchanged runtime gate uses a top score of {report.runtime_gate.top_score} and margin of {report.runtime_gate.margin}.</p>}
      <div className="overflow-x-auto"><table className="w-full text-sm text-left min-w-[350px]"><thead className="bg-slate-100"><tr><th className="p-2">Metric (lower is better)</th><th className="p-2">Raw</th><th className="p-2">Calibrated</th></tr></thead>
        <tbody>{([['Expected calibration error (10 bins)', 'ece_10_equal_width_bins'], ['Negative log likelihood', 'nll'], ['Multiclass Brier score', 'brier_multiclass']] as const).map(([name, key])=><tr key={key} className="border-b"><th scope="row" className="font-medium p-2">{name}</th><td className="p-2">{fixed(group.raw_calibration[key])}</td><td className="p-2">{group.temperature_calibration ? fixed(group.temperature_calibration[key]) : '—'}</td></tr>)}</tbody>
      </table></div>
      <div className="grid sm:grid-cols-3 gap-2 text-sm">
        <div className="rounded-lg border p-3"><p className="text-xs text-slate-500">Warm median</p><p className="font-semibold">{group.warm_latency.median_ms.toFixed(1)} ms/pair</p></div>
        <div className="rounded-lg border p-3"><p className="text-xs text-slate-500">Warm p95</p><p className="font-semibold">{group.warm_latency.p95_ms_nearest_rank.toFixed(1)} ms/pair</p></div>
        <div className="rounded-lg border p-3"><p className="text-xs text-slate-500">Cold first pair</p><p className="font-semibold">{(report.runtime.cold_start_and_first_pair_ms/1000).toFixed(2)} s</p></div>
      </div>
      <p className="text-xs text-slate-500 break-words">{report.runtime.platform} {report.runtime.machine} · {report.runtime.threads} CPU threads · peak process RSS {report.runtime.peak_process_rss_mib?.toFixed(0) ?? 'not measured'} MiB. This is one local run, not a deployed service latency guarantee.</p>
    </details>
    <p className="text-xs text-slate-500 break-words">Pinned model: {report.model.id} · {report.model.revision.slice(0, 12)}. {report.selection.training_overlap} Marathi uses machine-translated XNLI labels, not independently annotated Marathi. No misinformation accuracy estimate is available.</p>
  </section>;
}
