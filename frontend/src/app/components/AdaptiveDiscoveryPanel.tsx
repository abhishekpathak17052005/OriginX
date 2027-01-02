import { useState } from 'react';
import { Search, ArrowRight, Download, Compass, Loader2 } from 'lucide-react';
import { ReasoningResult } from './ReasoningResult';
import { runAdaptiveDiscovery, type DiscoveryMode, type AdaptiveDiscoveryReport, type InvestigationAgentReport, type DiscoveryCoverage } from '../services/api';
import benchmark from '../data/adaptiveDiscoveryReport.json';

const split = (text: string) => text.split('\n').filter(p=>p.trim());
const percentage = (value: number) => (value*100).toFixed(1)+'%';
const coverage = (c: DiscoveryCoverage) => c.total ? c.matched/c.total : 0;
const title = (s:string) => s.replaceAll('_',' ');
const safeLink = (value:string|null) => {try {const url=new URL(value||''); return ['http:','https:'].includes(url.protocol)&&!url.username&&!url.password?url.href:null;}catch{return null;}};

export function AdaptiveDiscoveryPanel({investigation}: {investigation?: InvestigationAgentReport}) {
  const [claim,setClaim]=useState('');
  const [seeds,setSeeds]=useState('');
  const [pool,setPool]=useState('');
  const [mode,setMode]=useState<DiscoveryMode>('plan');
  const [consent,setConsent]=useState(false);
  const [fictional,setFictional]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [report,setReport]=useState<AdaptiveDiscoveryReport>();
  const seedLines=split(seeds), poolLines=split(pool);
  const parts=claim.split(/[;\n]+/).filter(p=>p.trim());
  const invalid = !parts.length || parts.length>4 || seedLines.length>12 || seedLines.some(p=>p.length>2000)
    || (mode==='local' && (!poolLines.length || poolLines.length>40 || poolLines.some(p=>p.length>2000)))
    || (mode==='live' && (!consent || fictional));
  function clear() {setReport(undefined);setError('');setConsent(false);}
  function sample() {
    clear();setFictional(true);setMode('local');
    setClaim('The fictional North Bridge reopened on Monday after a safety inspection.');
    setSeeds('The fictional North Bridge was closed for maintenance.');
    setPool([
      'The fictional North Bridge maintenance budget was approved.',
      'The fictional North Bridge reopened on Monday.',
      'A safety inspection of the fictional North Bridge was scheduled before reopening.',
      'The fictional South Bridge hosted a cycling event.',
      'The fictional bridge reopened after a safety inspection, but the date was not published.',
      'The fictional North Bridge reopened on Monday.',
    ].join('\n'));
  }
  function importInvestigation() {
    if(!investigation)return;
    clear();setMode('plan');setFictional(investigation.mode==='demo');setClaim(investigation.claim);
    // Preserve newline-containing excerpts rather than silently splitting them.
    setSeeds(investigation.evidence.filter(e=>!e.text.includes('\n')).slice(0,12).map(e=>e.text).join('\n'));setPool('');
  }
  async function execute() {
    setReport(undefined);setError('');setBusy(true);
    try {setReport(await runAdaptiveDiscovery({mode,claim,seeds:seedLines,pool:mode==='local'?poolLines:[],allow_external_search:mode==='live'&&consent}));}
    catch(e){setError(e instanceof Error?e.message:'Unable to discover evidence.');}
    finally{setBusy(false);}
  }
  function exportReport(){
    if(!report)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify({fictional, ...report},null,2)],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download='originx-adaptive-discovery.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <section id="adaptive-discovery" className="ox-card p-5 space-y-5">
    <div className="flex items-center gap-2"><Compass size={20} className="text-blue-700"/><h2 className="text-lg font-semibold">Adaptive evidence discovery</h2></div>
    <p className="text-sm text-slate-600">Find missing claim terms, plan focused research questions and inspect new passages over two bounded rounds. Lexical coverage is not verification.</p>
    <div className="flex flex-wrap gap-2">
      <button disabled={busy} className="rounded-lg border px-3 py-2 text-sm" onClick={sample}>Load fictional case</button>
      {investigation&&<button disabled={busy} className="rounded-lg border px-3 py-2 text-sm" onClick={importInvestigation}>Copy current investigation (up to 12 single-line passages)</button>}
      <button disabled={busy} className="rounded-lg border px-3 py-2 text-sm" onClick={()=>{clear();setFictional(false);setClaim('');setSeeds('');setPool('');setMode('plan');}}>Clear</button>
    </div>
    {fictional&&<p className="rounded-lg bg-amber-50 p-2 text-sm text-amber-900">Fictional example. Live searches are disabled until you clear the example.</p>}
    <label htmlFor="discovery-claim" className="block text-sm font-medium">Claim (up to four parts separated by semicolons or new lines)</label>
    <textarea id="discovery-claim" disabled={busy} rows={3} maxLength={2000} className="w-full rounded-xl border bg-slate-50 p-3" value={claim} onChange={e=>{clear();setClaim(e.target.value);}}/>
    <label htmlFor="discovery-seeds" className="block text-sm font-medium">Existing evidence (optional, one passage per line)</label>
    <textarea id="discovery-seeds" disabled={busy} rows={4} maxLength={25000} className="w-full rounded-xl border bg-slate-50 p-3" value={seeds} onChange={e=>{clear();setSeeds(e.target.value);}}/>
    <p className="text-xs text-slate-500">{seedLines.length}/12 passages, 2,000 characters each. Never sent to NewsAPI.</p>
    <label htmlFor="discovery-mode" className="block text-sm font-medium">Discovery mode</label>
    <select id="discovery-mode" className="rounded-lg border bg-white p-2.5 text-sm" value={mode} disabled={busy} onChange={e=>{clear();setMode(e.target.value as DiscoveryMode);}}>
      <option value="plan">Offline research plan</option><option value="local">Search submitted candidate pool</option><option value="live" disabled={fictional}>Live NewsAPI search</option>
    </select>
    {mode==='local'&&<div className="space-y-2">
      <label htmlFor="discovery-pool" className="block text-sm font-medium">Candidate passages to discover (one per line)</label>
      <textarea id="discovery-pool" disabled={busy} rows={5} maxLength={82000} className="w-full rounded-xl border bg-slate-50 p-3" value={pool} onChange={e=>{clear();setPool(e.target.value);}}/>
      <p className="text-xs text-slate-500">{poolLines.length}/40 passages, 2,000 characters each. Local ranking only; no source verification.</p>
    </div>}
    {mode==='live'&&<label className="flex gap-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
      <input type="checkbox" checked={consent} disabled={busy} onChange={e=>{setConsent(e.target.checked);setReport(undefined);}}/>
      <span>I authorize sending claim-derived query terms to NewsAPI (up to 8 searches). Do not enter confidential information. Search terms can reflect gaps detected in the supplied evidence. Only snippets are retrieved; a backend key is required.</span>
    </label>}
    <button className="primary-button" disabled={busy||invalid} onClick={()=>void execute()}>{busy?<Loader2 size={16} className="animate-spin"/>:<Search size={16}/>} {busy?'Discovering evidence…':mode==='plan'?'Generate research plan':'Discover evidence'}</button>
    {error&&<p role="alert" className="rounded-lg bg-red-50 text-red-800 p-3 text-sm">{error}</p>}
    {report&&<div className="space-y-5" aria-live="polite">
      <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">Discovery report</h3><button className="rounded-lg border px-3 py-2 text-sm flex gap-2 items-center" onClick={exportReport}><Download size={16}/> Export JSON</button></div>
      <p className="text-xs text-slate-600">{title(report.stop_reason)} · {report.evidence.length} unique passages · {report.trace.length} {report.mode==='plan'?'planned queries':'search slots'}</p>
      {report.stop_reason.startsWith('provider_')&&<p className="bg-amber-50 text-amber-900 p-3 rounded-lg text-sm">Provider unavailable or rejected the search. Remaining searches skipped; review the retained evidence and plan.</p>}
      {report.parts.map(part=><article key={part.id} className="rounded-xl border p-4 space-y-3">
        <h4 className="font-semibold break-words">{part.id} · {part.text}</h4>
        <div className="flex items-center gap-3 flex-wrap"><span className="text-sm text-slate-600">Initial lexical coverage: <strong>{part.initial.matched}/{part.initial.total}</strong></span><ArrowRight size={16}/><span className="font-medium text-sm">Final: {part.final.matched}/{part.final.total}</span></div>
        <div className="h-2 rounded-full bg-slate-100 overflow-hidden"><div className="h-full bg-blue-600 transition-all" style={{width:percentage(coverage(part.final))}}/></div>
        <p className="text-sm text-slate-700 break-words">Remaining terms: {part.final.missing_terms.join(', ')||'None lexically missing; meaning and authenticity remain unverified.'}</p>
        <p className="text-sm font-medium">Next research question: {part.next_question}</p>
        <p className="text-xs text-slate-600">Passage-only rules: {title(part.state)}. No factual verdict.</p>
        <details className="text-sm"><summary className="cursor-pointer font-medium">Inspect passage-only comparisons ({part.relations.length})</summary><div className="space-y-2 mt-2">{part.relations.map(row=><div key={row.evidence_id} className="border-t pt-2"><a href={`#discovery-${row.evidence_id}`} className="text-blue-700 underline">{row.evidence_id}</a><ReasoningResult result={row}/></div>)}</div></details>
      </article>)}
      <h3 className="font-semibold">Adaptive search trace</h3>
      {report.trace.map(step=><article className="rounded-lg border p-3 space-y-2 text-sm" key={step.id}>
        <div className="flex gap-2 flex-wrap items-center justify-between"><span className="font-medium">{step.id} · {step.part_id} · Round {step.round}</span><span className="bg-slate-100 rounded px-2 py-1 text-xs">{title(step.status)}</span></div>
        <p className="text-xs text-slate-500">{title(step.strategy)}{step.page!==null?' · provider page '+step.page:''} · {step.returned_candidates} candidates received/selected</p>
        <p className="font-medium break-words">{step.question}</p>
        <p className="text-xs text-slate-600 break-words">Query: {step.query||'No searchable terms'}</p>
        <p className="text-xs text-slate-600">Lexical coverage {step.before.matched}/{step.before.total} → {step.after.matched}/{step.after.total}</p>
        <div className="flex gap-2 flex-wrap">{step.evidence_ids.map(id=><a key={id} href={`#discovery-${id}`} className="text-blue-700 underline">{id}</a>)}</div>
      </article>)}
      <h3 className="font-semibold">Evidence register</h3>
      {!report.evidence.length&&<p className="text-sm text-slate-600">No passages found. Review search questions or supply source text.</p>}
      {report.evidence.map(item=><article id={`discovery-${item.id}`} key={item.id} className="rounded-lg border p-3 text-sm space-y-1">
        <p className="text-xs font-medium text-slate-600">{item.id} · {title(item.origin)}{item.query_id?' · '+item.query_id:''}</p>
        <p className="whitespace-pre-wrap break-words">{item.text}</p>
        {item.publisher&&<p className="text-xs">Unverified publisher: {item.publisher}{item.published_at?' · '+item.published_at:''}</p>}
        {safeLink(item.url)&&<a className="text-blue-700 underline break-all" href={safeLink(item.url)!} target="_blank" rel="noopener noreferrer">Open unverified source link</a>}
        <p className="text-xs text-slate-500">Fingerprint: {item.normalized_sha256.slice(0,16)}…</p>
      </article>)}
      <details><summary className="cursor-pointer text-sm font-medium">Method and limitations</summary><ul className="list-disc pl-5 mt-2 text-xs space-y-1 text-slate-600">{report.limitations.map(l=><li key={l}>{l}</li>)}</ul></details>
    </div>}
    <div className="border-t pt-4 space-y-3">
      <h3 className="font-semibold">Public research replay — without upstream questions</h3>
      <p className="text-sm text-slate-600">Same initial two passages; up to two additional passages. 591 English claims. Measure known attachments and lexical coverage separately.</p>
      <div className="overflow-x-auto"><table className="w-full text-sm text-left">
        <thead><tr className="border-b"><th className="pr-3 py-2">Pool</th><th className="pr-3">Neutral coverage</th><th className="pr-3">Adaptive coverage</th><th>Known attachments (neutral → adaptive)</th></tr></thead>
        <tbody>{[{name:'591 records',data:benchmark.full_pool},{name:'40 records',data:benchmark.bounded_40}].map(({name,data})=><tr key={name} className="border-b"><td className="pr-3 py-2">{name}</td><td className="pr-3">{percentage(data.neutral_top_4.mean_lexical_coverage)}</td><td className="pr-3">{percentage(data.adaptive_top_4.mean_lexical_coverage)}</td><td>{data.neutral_top_4.known_attachment_hits} → {data.adaptive_top_4.known_attachment_hits}/{data.queries}</td></tr>)}</tbody>
      </table></div>
      <p className="text-sm text-amber-900 bg-amber-50 rounded-lg p-2">Coverage improved; known-attachment retrieval did not. This experimental workflow does not replace neutral investigation.</p>
      <details><summary className="cursor-pointer text-sm font-medium">Benchmark limitations</summary><ul className="list-disc pl-5 mt-2 text-xs text-slate-600 space-y-1">{benchmark.limitations.map(l=><li key={l}>{l}</li>)}</ul></details>
    </div>
  </section>;
}
