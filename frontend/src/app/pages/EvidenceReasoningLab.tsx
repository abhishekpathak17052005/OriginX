import { useState } from 'react';
import { FlaskConical, Scale, Loader2, Download } from 'lucide-react';
import { Sidebar } from '../components/Sidebar';
import { NliValidationPanel } from '../components/NliValidationPanel';
import { NliTrainingPanel } from '../components/NliTrainingPanel';
import { NliRegressionPanel } from '../components/NliRegressionPanel';
import { DomainCorpusPanel } from '../components/DomainCorpusPanel';
import { ModelReleaseGatePanel } from '../components/ModelReleaseGatePanel';
import { DatasetReviewPanel } from '../components/DatasetReviewPanel';
import { ExternalResearchPanel } from '../components/ExternalResearchPanel';
import { ReasoningResult, reasoningLabels } from '../components/ReasoningResult';
import { analyzeEvidenceReasoning, type ReasoningReport, type ReasoningLabel } from '../services/api';

export function EvidenceReasoningLab() {
  const [claim, setClaim] = useState('');
  const [passages, setPassages] = useState('');
  const [language, setLanguage] = useState<'en' | 'hi' | 'mr'>('en');
  const [comparison, setComparison] = useState<'rules' | 'rules_and_nli' | 'contextual' | 'contextual_and_nli'>('contextual');
  const [report, setReport] = useState<ReasoningReport>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const lines = passages.split('\n').map(s => s.trim()).filter(Boolean);
  const invalid = !claim.trim() || !lines.length || lines.length > 12 || lines.some(s => s.length > 2000);
  const clear = () => { setReport(undefined); setError(''); };
  async function run(mode: 'synthetic' | 'submitted') {
    clear(); setBusy(true);
    try {
      setReport(await analyzeEvidenceReasoning(mode === 'synthetic' ? { mode, language, comparison:comparison.startsWith('contextual')?'contextual':'rules' } : { mode, claim, passages: lines, comparison }));
    } catch (e) { setError(e instanceof Error ? e.message : 'Reasoning unavailable.'); }
    finally { setBusy(false); }
  }
  function download() {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a'); a.href = url; a.download = 'originx-evidence-reasoning.json'; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <div className="min-h-screen bg-slate-50 text-slate-900">
    <Sidebar/>
    <main className="ml-64 max-w-[1540px] space-y-6">
      <header><div className="flex items-center gap-2 text-sm font-medium text-blue-700"><Scale size={18}/> Evidence reasoning</div>
        <h1 className="mt-3 text-3xl font-bold">What does the passage actually say?</h1>
        <p className="mt-2 max-w-3xl text-slate-600">Compare the entity, measurement, time and purpose in source passages. Review the original rule baseline and contextual candidates; neither is a factual verdict.</p>
        <a href="#compare-passages" className="mt-3 inline-flex text-sm font-medium text-blue-700 underline underline-offset-2">Skip to claim and passage comparison</a>
      </header>
      <NliValidationPanel/>
      <NliTrainingPanel/>
      <NliRegressionPanel/>
      <ModelReleaseGatePanel/>
      <DomainCorpusPanel/>
      <DatasetReviewPanel/>
      <ExternalResearchPanel/>
      <section className="ox-card p-5 space-y-4">
        <h2 className="font-semibold flex items-center gap-2"><FlaskConical size={18} className="text-blue-700"/> Fixed fictional case</h2>
        <p className="text-sm text-slate-600">Try a metro notice in one language at a time. No external API or model needed.</p>
        <div className="flex flex-wrap items-center gap-2">
          {([['en','English'],['hi','हिन्दी'],['mr','मराठी']] as const).map(([key, title]) => <button key={key} disabled={busy} aria-pressed={language === key} className={`rounded-lg border px-4 py-2 text-sm ${language === key ? 'bg-blue-50 text-blue-800 border-blue-400' : 'bg-white'}`} onClick={() => {setLanguage(key);clear();}}>{title}</button>)}
          <button className="primary-button" disabled={busy} onClick={() => void run('synthetic')}>Run fictional example</button>
        </div>
      </section>
      <section id="compare-passages" className="ox-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="font-semibold">Compare your own passages</h2><div className="flex flex-wrap gap-2"><button disabled={busy} className="rounded-lg border px-3 py-2 text-xs" onClick={()=>{setClaim('The road will be closed for 2 hours tomorrow for maintenance.');setPassages('रखरखाव के लिए कल सड़क 120 मिनट बंद रहेगी।\nदेखभालीसाठी उद्या रस्ता ३ तास बंद राहणार आहे.\nआज सड़क २ घंटे बंद रहेगी।\nThe bridge will be closed for 2 hours tomorrow for maintenance.');setComparison('contextual');clear();}}>Fill fictional multilingual example</button><button disabled={busy} className="rounded-lg border px-3 py-2 text-xs" onClick={()=>{setClaim('The duration of the training is 150 minutes.');setPassages('The training lasts 2 hours and 30 minutes.\nThe training lasts 2 hours and 15 minutes.\nThe duration of the training is around 3 hours.');setComparison('contextual');clear();}}>Fill fictional measurement example</button></div></div>
        <label htmlFor="reason-claim" className="block text-sm font-medium">Claim</label>
        <textarea id="reason-claim" disabled={busy} maxLength={2000} rows={2} value={claim} onChange={e => {setClaim(e.target.value);clear();}} className="w-full rounded-xl border bg-slate-50 p-3" placeholder="Enter one claim"/>
        <label htmlFor="reason-passages" className="block text-sm font-medium">Evidence passages — one statement per line</label>
        <textarea id="reason-passages" disabled={busy} maxLength={25000} rows={5} value={passages} onChange={e => {setPassages(e.target.value);clear();}} className="w-full rounded-xl border bg-slate-50 p-3" placeholder="Paste up to 12 passages from sources you want to examine"/>
        <p className="text-xs text-slate-500">{lines.length}/12 passages · max 2,000 characters each. No source retrieval or storage by this endpoint.</p>
        <div className="flex flex-wrap items-end gap-3">
          <div><label htmlFor="reason-method" className="block text-sm font-medium mb-2">Comparison method</label><select id="reason-method" disabled={busy} value={comparison} className="rounded-lg border bg-white p-2.5 text-sm" onChange={e => {setComparison(e.target.value as typeof comparison);clear();}}><option value="contextual">Contextual offline engine</option><option value="contextual_and_nli">Contextual + local NLI comparison</option><option value="rules">Phase 7 baseline rules</option><option value="rules_and_nli">Baseline + local NLI</option></select></div>
          <button className="primary-button" disabled={busy || invalid} onClick={() => void run('submitted')}>{busy ? <Loader2 size={16} className="animate-spin"/> : <Scale size={16}/>} Compare statements</button>
        </div>
        {comparison.endsWith('_and_nli') && <p className="text-xs text-amber-700">Requires operator-provisioned weights. Contextual mode retains offline candidates and explicitly reports unavailability; baseline comparison requires model availability.</p>}
        {busy && <p role="status" className="text-sm text-slate-500">Comparing statements…</p>}
        {error && <div role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</div>}
      </section>
      {report && <>
        <section className="ox-card p-5 space-y-3">
          <div className="flex items-center justify-between flex-wrap gap-3"><p className="text-xs font-medium text-slate-500 uppercase">{report.provenance === 'synthetic' ? 'Fictional example' : 'Submitted text · source unverified'}</p><button onClick={download} className="flex items-center gap-2 rounded-lg border px-3 py-2 text-sm"><Download size={16}/> Export JSON</button></div>
          <h2 className="text-lg font-semibold break-words">{report.claim}</h2>
          <div className="grid sm:grid-cols-3 gap-2">{(Object.keys(reasoningLabels) as ReasoningLabel[]).map(key => <div key={key} className={`rounded-xl border p-3 ${reasoningLabels[key].color}`}><p className="text-sm">{reasoningLabels[key].label}</p><p className="text-2xl font-bold mt-1">{report.counts[key]}</p></div>)}</div>
          {report.baseline_counts && <div className="text-xs text-slate-600 border rounded-lg p-3">Phase 7 baseline: {Object.entries(report.baseline_counts).map(([key,v])=>`${reasoningLabels[key as ReasoningLabel].label}: ${v}`).join(' · ')}. Compare each candidate below.</div>}
          {report.nli_status==='unavailable'&&<p className="rounded-lg bg-amber-50 text-amber-900 p-3 text-sm">{report.nli_message}</p>}
          {report.nli && <p className="text-xs text-slate-500 break-words">Local NLI: {report.nli.model} · revision {report.nli.revision.slice(0, 12)}. Results are separate from rule candidates.</p>}
        </section>
        <section className="space-y-3">{report.rows.map((row, index) => {
          const model = report.nli?.rows[index];
          return <article key={index} className="ox-card p-5 space-y-3"><p className="font-medium break-words">{row.text}</p><ReasoningResult result={row}/>
            {model && <div className="rounded-lg border border-blue-200 bg-blue-50/50 p-3 space-y-1"><p className="text-sm font-medium">Local NLI: {model.prediction ?? model.status.replaceAll('_', ' ')}</p>{model.scores && <p className="text-xs text-slate-600">{Object.entries(model.scores).map(([k, v]) => `${k}: ${v.toFixed(3)}`).join(' · ')} — uncalibrated classifier scores</p>}{report.nli_review?.[index]&&<p className="text-xs font-medium text-blue-800">Comparison: {report.nli_review[index].replaceAll("_"," ")}. No automatic override.</p>}</div>}
          </article>;
        })}</section>
        <details className="ox-card p-4"><summary className="font-medium cursor-pointer">Limitations</summary><ul className="list-disc pl-5 space-y-2 mt-2 text-sm text-slate-600">{report.limitations.map(note => <li key={note}>{note}</li>)}{report.nli && <li>{report.nli.limitations}</li>}</ul></details>
      </>}
    </main>
  </div>;
}
