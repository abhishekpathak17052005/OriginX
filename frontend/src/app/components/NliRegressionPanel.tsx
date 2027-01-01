import { useState } from 'react';
import { Download, ShieldAlert, Scale } from 'lucide-react';
import report from '../data/nliRegressionReport.json';

const keys = ['xnli_held_out','nan_nli','indic_mr','fictional_contrast'] as const;
type Dataset = typeof keys[number];
const names: Record<Dataset,string> = {
  xnli_held_out:'XNLI · English/Hindi',
  nan_nli:'NaN-NLI · negation',
  indic_mr:'IndicXNLI · translated Marathi',
  fictional_contrast:'OriginX · fictional contrasts',
};
const percent = (n: number | null) => n === null ? '—' : `${(100*n).toFixed(1)}%`;
const decimal = (n: number | null) => n === null ? '—' : n.toFixed(3);

export function NliRegressionPanel() {
  const [dataset,setDataset] = useState<Dataset>('xnli_held_out');
  const [mode,setMode] = useState<'raw'|'calibrated'>('raw');
  const models = (['frozen','adapted'] as const).map(key => ({
    key, label:key === 'frozen' ? 'Frozen baseline' : 'Trained adapter',
    data: report.models[key].datasets[dataset], temperature: report.models[key].temperature,
  }));
  const calibratedAvailable = models.every(m => m.data.experimental_calibrated_gate !== null);
  const comparison = report.paired_comparison[dataset].top1;
  const challenge = dataset === 'fictional_contrast';
  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(report,null,2)+'\n'],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download='originx-external-nli-regression.json';a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <section className="ox-card space-y-4 p-5" aria-labelledby="regression-heading">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 id="regression-heading" className="flex items-center gap-2 font-semibold"><Scale size={19} className="text-blue-700"/> External model regression & calibration</h2>
        <p className="mt-1 text-sm text-slate-600">Actual CPU inference on identical benchmark pairs. Each model's experimental temperature was fitted on the separate 120-pair XNLI calibration selection.</p></div>
      <button onClick={download} className="flex items-center gap-2 rounded-lg border px-3 py-2 text-sm"><Download size={16}/> Export regression report</button>
    </div>
    <div className="flex flex-wrap gap-2" role="group" aria-label="Regression dataset">
      {keys.map(key=><button key={key} aria-pressed={dataset===key} onClick={()=>{setDataset(key);setMode('raw');}} className={`rounded-lg border px-3 py-2 text-sm ${dataset===key?'border-blue-400 bg-blue-50 text-blue-800':'bg-white text-slate-700'}`}>{names[key]}</button>)}
    </div>
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      <div className="rounded-lg border p-3"><p className="text-xs text-slate-500">Pairs compared</p><p className="text-xl font-bold">{report.rows[dataset]}</p></div>
      <div className="rounded-lg border p-3"><p className="text-xs text-slate-500">Both correct · top-1</p><p className="text-xl font-bold">{comparison.both_correct}</p></div>
      <div className="rounded-lg border p-3"><p className="text-xs text-slate-500">Only frozen correct</p><p className="text-xl font-bold">{comparison.frozen_only}</p></div>
      <div className="rounded-lg border p-3"><p className="text-xs text-slate-500">Only adapted correct</p><p className="text-xl font-bold">{comparison.adapted_only}</p></div>
    </div>
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-left text-sm">
        <caption className="pb-2 text-left font-medium">Unchanged runtime gate (top score ≥ 0.85, margin ≥ 0.20)</caption>
        <thead className="bg-slate-100 text-xs text-slate-600"><tr><th scope="col" className="p-2">Model</th><th scope="col" className="p-2">Top-1 accuracy</th><th scope="col" className="p-2">Top-1 macro F1</th><th scope="col" className="p-2">Coverage</th><th scope="col" className="p-2">Accuracy when decided</th><th scope="col" className="p-2">Wrong directional</th><th scope="col" className="p-2">False support¹</th></tr></thead>
        <tbody>{models.map(m=>{const t=m.data.top1.overall,g=m.data.runtime_gate.overall;return <tr key={m.key} className="border-b border-slate-100"><th scope="row" className="p-2 font-medium">{m.label}</th><td className="p-2">{percent(t.accuracy_counting_unresolved_as_incorrect)} ({t.correct}/{t.total})</td><td className="p-2">{decimal(t.macro_f1)}</td><td className="p-2">{percent(g.coverage)}</td><td className="p-2">{percent(g.accuracy_when_decided)}</td><td className="p-2">{g.directional.incorrect}/{g.directional.predictions}</td><td className="p-2">{g.false_support}</td></tr>;})}</tbody>
      </table>
      <p className="mt-2 text-xs text-slate-500">¹ Gold contradiction predicted as entailment. Wrong directional includes any incorrect entailment or contradiction prediction. Lower coverage can reduce errors without improving underlying classification.</p>
    </div>
    <div className="overflow-x-auto">
      <table className="w-full min-w-[540px] text-left text-sm">
        <caption className="pb-2 text-left font-medium">Experimental calibration · not deployed</caption>
        <thead className="bg-slate-100 text-xs text-slate-600"><tr><th scope="col" className="p-2">Model</th><th scope="col" className="p-2">Temperature</th><th scope="col" className="p-2">ECE raw → calibrated</th><th scope="col" className="p-2">Gated coverage</th><th scope="col" className="p-2">Wrong directional</th></tr></thead>
        <tbody>{models.map(m=>{const c=m.data.temperature_calibration,g=m.data.experimental_calibrated_gate?.overall;return <tr key={m.key} className="border-b border-slate-100"><th scope="row" className="p-2 font-medium">{m.label}</th><td className="p-2">{c?m.temperature.toFixed(2):'—'}</td><td className="p-2">{decimal(m.data.raw_calibration.ece_10_equal_width_bins)} → {c?decimal(c.ece_10_equal_width_bins):'—'}</td><td className="p-2">{g?percent(g.coverage):'—'}</td><td className="p-2">{g?g.directional.incorrect:'—'}</td></tr>;})}</tbody>
      </table>
      <p className="mt-2 text-xs text-slate-500">{calibratedAvailable?'ECE uses ten equal-width confidence bins; lower is better. The confidence adjustment may sharply reduce coverage.':'No transferred calibration is reported for Marathi or the mixed-language authored contrast suite.'}</p>
    </div>
    <details className="space-y-3 rounded-lg border p-3">
      <summary className="cursor-pointer font-medium">Confidence threshold and error trade-off</summary>
      <div className="flex flex-wrap items-center gap-3"><label className="text-sm">Probability view <select className="ml-2 rounded-lg border bg-white p-2" value={mode} onChange={e=>setMode(e.target.value as typeof mode)}><option value="raw">Raw confidence</option><option value="calibrated" disabled={!calibratedAvailable}>Experimental temperature</option></select></label><p className="text-xs text-slate-600">Fixed illustrative sweep; no evaluation-selected threshold.</p></div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[590px] text-left text-sm">
          <thead className="bg-slate-100 text-xs text-slate-600"><tr><th scope="col" className="p-2">Top score</th><th scope="col" className="p-2">Frozen coverage</th><th scope="col" className="p-2">Frozen wrong directional</th><th scope="col" className="p-2">Adapter coverage</th><th scope="col" className="p-2">Adapter wrong directional</th></tr></thead>
          <tbody>{(mode==='calibrated'&&calibratedAvailable?models[0].data.calibrated_risk_sweep!:models[0].data.raw_risk_sweep).map((row,i)=>{const other=(mode==='calibrated'&&calibratedAvailable?models[1].data.calibrated_risk_sweep!:models[1].data.raw_risk_sweep)[i];return <tr key={row.threshold} className={`border-b border-slate-100 ${row.threshold===.85?'bg-blue-50':''}`}><th scope="row" className="p-2">{row.threshold.toFixed(2)}</th><td className="p-2">{percent(row.coverage)}</td><td className="p-2">{row.wrong_directional}</td><td className="p-2">{percent(other.coverage)}</td><td className="p-2">{other.wrong_directional}</td></tr>;})}</tbody>
        </table>
      </div>
    </details>
    {challenge && <div className="rounded-lg border p-3 text-sm"><p className="font-medium">Fictional contrast consistency</p>
      {(['frozen','adapted'] as const).map(m=>{const c=report.models[m].datasets.fictional_contrast.fictional_contrasts.top1;return <p key={m} className="mt-2">{m==='frozen'?'Frozen':'Adapted'}: {c.language_triplets_all_correct}/{c.language_triplets} complete language triplets correct; {c.translation_families_all_correct}/{c.translation_families} multilingual claim families correct in all three languages.</p>;})}
      <p className="mt-2 text-xs text-slate-500">All 72 are fictional, author-labeled contrasts. Independent labels/translations remain pending.</p>
    </div>}
    <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950"><ShieldAlert size={19} className="mt-0.5 shrink-0"/><div><p className="font-medium">{report.promotion_screen.passed_research_screen?'Research screen passed; not deployed':'Research screen failed; adapter not promoted'}</p><p className="mt-1">Frozen runtime retained. Public diagnostics are not a new blind test, and the authored contrast suite needs independent review. Neither confidence nor NLI accuracy proves factual truth.</p></div></div>
    <a className="text-sm text-blue-700 underline" href="https://github.com/abhishekpathak17052005/OriginX/blob/main/docs/NLI_REGRESSION.md" target="_blank" rel="noreferrer">Regression protocol and reproduction instructions</a>
  </section>;
}
