import { useState } from 'react';
import { Link } from 'react-router';
import { Activity, ArrowRight, BellRing, Download, FlaskConical, Network, ScanSearch, Route } from 'lucide-react';
import { ProvenancePanel } from '../components/ProvenancePanel';
import { Sidebar } from '../components/Sidebar';
import { EvidenceGraphPanel } from '../components/EvidenceGraphPanel';
import { NarrativeEvolutionPanel } from '../components/NarrativeEvolutionPanel';
import { RiskAlertsPanel } from '../components/RiskAlertsPanel';
import { runDemoCase, type DemoCaseReport } from '../services/api';

const stages = [
  { title: 'Evidence', icon: Network, path: '/evidence-graph' },
  { title: 'Narrative', icon: Activity, path: '/narrative-evolution' },
  { title: 'Risk replay', icon: BellRing, path: '/risk-alerts' },
  { title: 'Media', icon: ScanSearch, path: '/media-forensics' },
  { title: 'Source trail', icon: Route, path: '/source-provenance' },
];

function png(data?: string) {
  return data && /^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(data) ? data : undefined;
}

export function DemoCaseLab() {
  const [report, setReport] = useState<DemoCaseReport>();
  const [stage, setStage] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function run() {
    setBusy(true); setError(''); setReport(undefined); setStage(0);
    try { setReport(await runDemoCase()); }
    catch (e) { setError(e instanceof Error ? e.message : 'Demo unavailable. Check the backend and retry.'); }
    finally { setBusy(false); }
  }
  function download() {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url; a.download = 'originx-fictional-case.json'; a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const reviewCount = report?.risk.windows.filter(w => w.state === 'review_now').length ?? 0;
  return <div className="min-h-screen bg-slate-50 text-slate-900">
    <Sidebar />
    <main className="ml-64 max-w-[1540px] space-y-6">
      <header>
        <div className="flex items-center gap-2 text-sm font-medium text-blue-700"><FlaskConical size={18}/> Guided investigation</div>
        <Link to="/investigation-brief" className="inline-flex mt-3 items-center gap-2 text-sm font-medium text-blue-700">Run the unified evidence investigation <ArrowRight size={16}/></Link>
        <h1 className="mt-3 text-4xl font-semibold">Follow a rumour from claim to context.</h1>
        <p className="mt-2 max-w-3xl text-slate-600">One fictional metro maintenance case, five separate fictional datasets. Explore conflicting reporting, changed wording, activity signals, an altered notice and source references.</p>
      </header>
      <section className="rounded-2xl border bg-white p-6 space-y-4">
        <div className="flex flex-wrap items-center gap-3"><span className="rounded-full bg-amber-100 text-amber-900 px-3 py-1 text-xs font-semibold">FICTIONAL · NO LIVE DATA</span><span className="text-sm text-slate-500">No external API keys or database required</span></div>
        <h2 className="text-xl font-semibold">“Metro service will be suspended for 24 hours tomorrow for maintenance.”</h2>
        <p className="text-sm text-slate-600">The exercise asks whether the 24-hour wording is supported, how the 2-hour variant changes, and what the supplied observations can actually establish.</p>
        <div className="flex flex-wrap gap-3">
          <button className="primary-button" onClick={run} disabled={busy}>{busy ? 'Running investigation…' : report ? 'Run again' : 'Run fictional investigation'} <ArrowRight size={17}/></button>
          {report && <button className="flex items-center gap-2 px-4 py-2 rounded-lg border text-sm font-medium" onClick={download}><Download size={17}/> Export fictional report</button>}
        </div>
        <div aria-live="polite" className="text-sm text-slate-500">{busy ? 'Computing all five reports locally on the server.' : report ? `Completed in ${report.runtime_ms} ms of server computation · lexical comparison · offline datasets` : ''}</div>
        {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
      </section>
      {report && <>
        <section className="grid sm:grid-cols-2 xl:grid-cols-4 gap-3" aria-label="Investigation results">
          {[
            { value: report.evidence.coverage.unique_articles, label: 'Unique article records', note: `${report.evidence.coverage.possible_dependence_groups} possible shared-provenance group(s)` },
            { value: report.narrative.coverage.recorded_parent_links, label: 'Recorded parent links', note: 'Not an inferred true origin' },
            { value: reviewCount, label: 'Review-now windows', note: 'Historical fictional replay' },
            { value: report.media.comparison?.difference ? `${report.media.comparison.difference.changed_pixel_percent.toFixed(2)}%` : '—', label: 'Changed preview pixels', note: 'Not a manipulation probability' },
          ].map(item => <div key={item.label} className="rounded-xl border bg-white p-4"><div className="text-sm text-slate-500">{item.label}</div><strong className="block mt-2 text-3xl">{item.value}</strong><p className="mt-1 text-xs text-slate-500">{item.note}</p></div>)}
        </section>
        <div className="grid grid-cols-2 lg:grid-cols-5 gap-2" aria-label="Investigation stages">
          {stages.map((step, index) => <button key={step.title} onClick={() => setStage(index)} aria-pressed={stage === index} className={`flex items-center gap-2 rounded-xl border p-3 text-sm font-medium ${stage === index ? 'border-blue-500 bg-blue-50 text-blue-800' : 'bg-white text-slate-600'}`}><step.icon size={19}/>{step.title}</button>)}
        </div>
        <section aria-label={stages[stage].title} className="space-y-4">
          {stage === 0 && <><div className="rounded-xl bg-amber-50 border border-amber-200 p-4 text-sm text-amber-900">Review conflicting cues rather than counting articles as independent votes. The fictional graph contains {report.evidence.coverage.duplicate_observations} duplicate observation(s).</div><EvidenceGraphPanel graph={report.evidence}/></>}
          {stage === 1 && <NarrativeEvolutionPanel report={report.narrative} isDarkMode={false}/>}
          {stage === 2 && <RiskAlertsPanel report={report.risk} dark={false}/>}
          {stage === 3 && <div className="rounded-2xl border bg-white p-5 space-y-4"><h2 className="text-lg font-semibold">Compare the fictional notices</h2><p className="text-sm text-slate-600">{report.media.demo_ground_truth} Visual differences alone do not prove deception.</p><div className="grid md:grid-cols-3 gap-3">{[
            { title: 'Reference notice', data: report.media.reference?.preview },
            { title: 'Investigated notice', data: report.media.image.preview },
            { title: 'Aligned difference map', data: report.media.comparison?.difference?.heatmap },
          ].map(image => <figure key={image.title} className="space-y-2"><figcaption className="text-sm font-medium">{image.title}</figcaption><img className="w-full rounded-lg border object-contain" src={png(image.data)} alt={image.title}/></figure>)}</div><p className="text-sm text-slate-600">Relation: {report.media.comparison?.relation.replaceAll('_', ' ')} · dHash distance: {report.media.comparison?.dhash_distance}/64</p></div>}
          {stage === 4 && (report.source_trail ? <ProvenancePanel report={report.source_trail}/> : <p className="text-sm text-slate-600">Update the backend to run the source-trail stage.</p>)}
          <div className="flex flex-wrap items-center justify-between gap-3"><Link to={stages[stage].path} className="text-sm font-medium text-blue-700">Open full {stages[stage].title.toLowerCase()} lab</Link>{stage < stages.length - 1 && <button className="primary-button" onClick={() => setStage(stage + 1)}>Next: {stages[stage + 1].title} <ArrowRight size={16}/></button>}</div>
        </section>
        <details className="rounded-xl border bg-white p-4"><summary className="cursor-pointer font-medium">What this demo does not establish</summary><ul className="mt-3 space-y-2 list-disc pl-5 text-sm text-slate-600">{report.limitations.map(item => <li key={item}>{item}</li>)}</ul></details>
      </>}
    </main>
  </div>;
}
