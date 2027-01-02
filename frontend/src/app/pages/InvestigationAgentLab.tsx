import { useState } from 'react';
import { ListChecks, FlaskConical, Loader2, Download, Search, ShieldAlert } from 'lucide-react';
import { Sidebar } from '../components/Sidebar';
import { ReasoningResult } from '../components/ReasoningResult';
import { EvidenceContextPanel } from '../components/EvidenceContextPanel';
import { AdaptiveDiscoveryPanel } from '../components/AdaptiveDiscoveryPanel';
import { EvidenceQualityPanel } from '../components/EvidenceQualityPanel';
import { InvestigationQaPanel } from '../components/InvestigationQaPanel';
import { InvestigationValidationPanel } from '../components/InvestigationValidationPanel';
import { InvestigationSemanticReviewPanel } from '../components/InvestigationSemanticReviewPanel';
import { SemanticReviewValidationPanel } from '../components/SemanticReviewValidationPanel';
import { runInvestigationAgent, type AgentMode, type InvestigationAgentReport } from '../services/api';

const states = {
  conflicting_candidates: ['Conflicting passages', 'border-amber-200 bg-amber-50 text-amber-900'],
  support_candidates_only: ['Support candidates only', 'border-emerald-200 bg-emerald-50 text-emerald-900'],
  contradiction_candidates_only: ['Contradiction candidates only', 'border-rose-200 bg-rose-50 text-rose-900'],
  insufficient: ['Insufficient aligned evidence', 'border-slate-200 bg-slate-50 text-slate-700'],
};
const statusLabels: Record<string, string> = {
  completed: 'Passages returned', no_usable_results: 'No usable results', provider_unavailable: 'Provider not configured',
  provider_blocked: 'Provider rejected request or quota', provider_blocked_skipped: 'Skipped — provider blocked', timed_out: 'Timed out', provider_error: 'Provider error', planned_only: 'Planned, not executed', invalid_query: 'No searchable terms',
};
function safeLink(value: string | null) {
  try { const url = new URL(value || ''); return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : null; }
  catch { return null; }
}

export function InvestigationAgentLab() {
  const [claim, setClaim] = useState('');
  const [passages, setPassages] = useState('');
  const [mode, setMode] = useState<'submitted' | 'live'>('submitted');
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<InvestigationAgentReport>();
  const [error, setError] = useState('');
  const parts = claim.split(/[;\n]+/).map(p => p.trim()).filter(Boolean);
  const lines = passages.split('\n').map(p => p.trim()).filter(Boolean);
  const invalid = !parts.length || parts.length > 4 || lines.length > 12 || lines.some(p => p.length > 2000);
  function clear() { setReport(undefined); setError(''); }
  async function run(requestMode: AgentMode) {
    clear(); setBusy(true);
    try {
      setReport(await runInvestigationAgent(requestMode === 'demo' ? { mode: 'demo' } : {
        mode: requestMode, claim, passages: lines, allow_external_search: requestMode === 'live' && consent,
      }));
    } catch (e) { setError(e instanceof Error ? e.message : 'Investigation unavailable.'); }
    finally { setBusy(false); }
  }
  function download() {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a'); a.href = url; a.download = 'originx-investigation-agent.json'; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <div className="min-h-screen bg-slate-50 text-slate-900"><Sidebar/>
    <main className="ml-64 max-w-[1540px] space-y-6">
      <header><div className="flex items-center gap-2 text-sm font-medium text-blue-700"><ListChecks size={18}/> Investigation agent</div>
        <h1 className="mt-3 text-3xl font-bold">Investigate a multi-part claim</h1>
        <p className="mt-2 max-w-3xl text-slate-600">Separate claims, compare evidence, and plan a second search for the gaps. Inspect the exact passages and search trace rather than accepting a single truth score.</p>
        <a href="#evidence-quality" className="mt-3 mr-4 inline-flex text-sm font-medium text-blue-700 underline underline-offset-2">Evidence quality audit</a>
        <a href="#adaptive-discovery" className="mt-3 mr-4 inline-flex text-sm font-medium text-blue-700 underline underline-offset-2">Adaptive evidence discovery</a>
        <a href="#evidence-context" className="mt-3 mr-4 inline-flex text-sm font-medium text-blue-700 underline underline-offset-2">Question-aware evidence triage</a>
        <a href="#investigation-validation" className="mt-3 inline-flex text-sm font-medium text-blue-700 underline underline-offset-2">Review measured retrieval and reasoning limitations</a>
      </header>
      <section className="ox-card p-5 flex flex-wrap items-center justify-between gap-4">
        <div><h2 className="font-semibold flex items-center gap-2"><FlaskConical size={18} className="text-blue-700"/> Fictional investigation</h2>
          <p className="mt-1 text-sm text-slate-600">Three claims, a copied bulletin, a conflicting notice and a missing record. Offline simulation.</p></div>
        <button className="primary-button" disabled={busy} onClick={() => void run('demo')}>Run fictional investigation</button>
      </section>
      <section className="ox-card p-5 space-y-4">
        <h2 className="font-semibold">Investigate your own claim</h2>
        <label htmlFor="agent-claim" className="block text-sm font-medium">Claim parts — use semicolons or new lines</label>
        <textarea id="agent-claim" disabled={busy} maxLength={2000} rows={4} value={claim} onChange={e => {setClaim(e.target.value); clear();}} className="w-full rounded-xl border bg-slate-50 p-3" placeholder="Enter up to four independently testable statements"/>
        <p className="text-xs text-slate-500">{parts.length}/4 parts · {claim.length}/2,000 characters. Review the split; conjunctions are not split automatically.</p>
        {!!parts.length && <ol className="list-decimal pl-5 text-sm space-y-1">{parts.map((part, i) => <li className="break-words" key={i}>{part}</li>)}</ol>}
        <label htmlFor="agent-passages" className="block text-sm font-medium">Optional evidence — one complete passage per line</label>
        <textarea id="agent-passages" disabled={busy} maxLength={25000} rows={4} value={passages} onChange={e => {setPassages(e.target.value); clear();}} className="w-full rounded-xl border bg-slate-50 p-3" placeholder="Paste existing source passages (up to 12)"/>
        <p className="text-xs text-slate-500">{lines.length}/12 passages · max 2,000 characters each. Submitted text is not a verified source.</p>
        <label htmlFor="agent-mode" className="block text-sm font-medium">Search mode</label>
        <select id="agent-mode" disabled={busy} value={mode} className="w-full sm:w-auto rounded-lg border bg-white p-2.5 text-sm" onChange={e => {setMode(e.target.value as typeof mode); setConsent(false); clear();}}>
          <option value="submitted">Offline — compare and plan</option><option value="live">Live — search NewsAPI</option>
        </select>
        {mode === 'live' && <label className="flex gap-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900"><input type="checkbox" disabled={busy} checked={consent} onChange={e => {setConsent(e.target.checked);clear();}}/><span>I authorize sending claim-derived queries to NewsAPI. Do not include confidential or personal information. Pasted evidence is not sent. A configured backend key is required.</span></label>}
        <button className="primary-button" disabled={busy || invalid || (mode === 'live' && !consent)} onClick={() => void run(mode)}><Search size={16}/> {mode === 'live' ? 'Search and investigate' : 'Compare and plan'}</button>
      </section>
      {busy && <p role="status" className="flex items-center gap-2 text-sm text-slate-600"><Loader2 className="animate-spin" size={18}/> Running bounded investigation… Live searches may take up to 48 seconds.</p>}
      {error && <p role="alert" className="rounded-xl bg-red-50 p-4 text-red-800">{error}</p>}
      {report && <>
        <section className="ox-card p-5 space-y-4" aria-live="polite">
          <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="font-semibold text-lg">Investigation report</h2><button onClick={download} className="flex items-center gap-2 rounded-lg border px-3 py-2 text-sm"><Download size={16}/> Export JSON</button></div>
          <div className="flex items-start gap-2 text-sm text-amber-900 rounded-lg bg-amber-50 p-3"><ShieldAlert size={18} className="shrink-0"/> {report.mode === 'demo' ? 'Fictional records only — simulated searches; not real evidence.' : report.mode === 'submitted' ? 'Offline analysis of submitted text. Queries are suggestions, not searches.' : 'Live snippets, not independently verified documents or factual verdicts.'}</div>
          {report.stop_reason === 'provider_rejected_or_quota' && <p className="text-sm text-red-800" role="status">NewsAPI rejected the request or quota was exhausted. Remaining searches were skipped; retained passages are still available.</p>}
          {report.stop_reason === 'provider_unconfigured' && <p className="text-sm text-red-800" role="status">NewsAPI is not configured. No live search was performed; submitted evidence and query plans are retained.</p>}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">{[
            ['Claim parts', report.coverage.parts], ['Unique passages', report.coverage.unique_passages],
            ['Conflicting parts', report.coverage.conflicting_parts], ['Insufficient parts', report.coverage.insufficient_parts],
          ].map(([label, count])=><div key={label} className="rounded-xl border p-3"><p className="text-sm text-slate-600">{label}</p><p className="font-bold text-2xl">{count}</p></div>)}</div>
          <p className="text-xs text-slate-500 break-words">{report.coverage.observations} observations · {report.coverage.queries_attempted}/{report.budget.max_queries} {report.mode === 'demo' ? 'simulated lookups' : 'search attempts'} · {report.stop_reason.replaceAll('_', ' ')}</p>
        </section>
        <InvestigationSemanticReviewPanel investigation={report}/>
        <section className="space-y-3"><h2 className="text-lg font-semibold">Findings and remaining evidence gaps</h2>
          {report.parts.map(part => <article className="ox-card p-5 space-y-3" key={part.id}>
            <div className="flex flex-wrap items-center gap-2"><span className="text-xs font-medium text-slate-500">{part.id}</span><span className={`rounded-md border px-2 py-1 text-xs font-medium ${states[part.state][1]}`}>{states[part.state][0]}</span></div>
            <h3 className="font-semibold break-words">{part.text}</h3><p className="text-sm text-slate-600">{part.gap}</p>
            <div className="space-y-2">{part.relations.filter(r => r.label !== 'insufficient').map(row => <div key={row.evidence_id} className="rounded-lg border p-3 space-y-2">
              <a className="font-medium text-blue-700 underline text-sm" href={`#agent-${row.evidence_id}`}>{row.evidence_id} · View passage and observations</a>
              <p className="text-sm break-words">{report.evidence.find(e=>e.id===row.evidence_id)?.text}</p><ReasoningResult result={row}/>
            </div>)}</div>
            {part.insufficient_count > 0 && <details className="rounded-lg border p-3 text-sm"><summary className="cursor-pointer">{part.insufficient_count} non-aligned passage comparisons</summary>{part.relations.filter(r=>r.label==='insufficient').map(row=><div key={row.evidence_id} className="border-t mt-2 pt-2"><a className="text-blue-700 underline" href={`#agent-${row.evidence_id}`}>{row.evidence_id}</a><ReasoningResult result={row}/></div>)}</details>}
          </article>)}
        </section>
        <section className="ox-card p-5 space-y-3"><h2 className="font-semibold text-lg">Two-round search trace</h2><p className="text-sm text-slate-600">Round 1: neutral search. Round 2: continue the neutral ranking when the first live search provides no aligned evidence, or adapt the query and prioritize novel passages.</p>
          {[1,2].map(round => <div key={round} className="space-y-2"><h3 className="font-medium text-sm">Round {round}</h3>{report.trace.filter(q=>q.round===round).map(q=><article key={q.id} className="rounded-lg border p-3 space-y-1"><div className="flex flex-wrap gap-2 items-center justify-between"><p className="text-sm font-medium">{q.id} · {q.part_id}</p><span className="text-xs bg-slate-100 rounded px-2 py-1">{statusLabels[q.status] || q.status}</span></div><p className="text-xs text-slate-600">{q.purpose}</p>{q.strategy && <p className="text-xs text-slate-600">{q.strategy.replaceAll("_", " ")} · page {q.page} · {q.returned}/{q.candidate_limit} usable candidates returned · {q.new_passages} new passages</p>}<p className="text-sm break-words">{q.query || 'No searchable terms'}{q.query_truncated ? ' (query shortened)' : ''}</p><div className="flex flex-wrap gap-2 text-xs text-blue-700">{q.evidence_ids.map(id=><a key={id} href={`#agent-${id}`} className="underline">{id}</a>)}</div></article>)}</div>)}
        </section>
        <section className="space-y-3"><h2 className="font-semibold text-lg">Evidence register</h2>
          {!report.evidence.length && <p className="ox-card p-4 text-sm text-slate-600">No usable passages. Follow the search plan or add original source text.</p>}
          {report.evidence.map(item=><article id={`agent-${item.id}`} key={item.id} className="ox-card p-5 space-y-3 scroll-mt-20"><p className="font-medium text-sm">{item.id} · {item.observations.length} observed records</p><p className="break-words">{item.text}</p><div className="space-y-2">{item.observations.map((o,i)=>{
            const link = safeLink(o.url);
            return <div key={i} className="rounded-lg border p-3 text-sm space-y-1"><p className="font-medium break-words">{o.publisher || 'Publisher not supplied'}</p><p className="text-xs text-slate-600">{o.origin.replaceAll('_',' ')} · {o.field} · {o.query_id || 'Submitted directly'}{o.published_at ? ' · ' + o.published_at : ''}</p>{o.title && <p className="break-words">{o.title}</p>}{o.exact_text !== item.text && <p className="break-words text-xs">Exact observed text: {o.exact_text}</p>}{link && <a href={link} target="_blank" rel="noopener noreferrer" className="text-blue-700 underline break-all">Open unverified source link</a>}</div>;
          })}</div>{item.observations.length > 1 && <p className="text-xs text-amber-800">Matching normalized text grouped under one evidence ID; independence is unverified.</p>}</article>)}
        </section>
        <details className="ox-card p-4"><summary className="font-medium cursor-pointer">Method and limitations</summary><ul className="list-disc pl-5 mt-3 space-y-2 text-sm text-slate-600">{report.limitations.map(l=><li key={l}>{l}</li>)}</ul></details>
      </>}
      <EvidenceQualityPanel investigation={report}/>
      <AdaptiveDiscoveryPanel investigation={report}/>
      <EvidenceContextPanel investigation={report}/>
      <InvestigationQaPanel/>
      <InvestigationValidationPanel/>
      <SemanticReviewValidationPanel/>
    </main></div>;
}
