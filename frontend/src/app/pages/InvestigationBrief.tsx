import { useState } from 'react';
import { Link } from 'react-router';
import { ArrowRight, ClipboardList, Download, FileSearch, FlaskConical, ListChecks, Loader2, Plus, Route, ShieldCheck, Trash2 } from 'lucide-react';
import { Sidebar } from '../components/Sidebar';
import { ReasoningResult, reasoningLabels } from '../components/ReasoningResult';
import { runInvestigationBrief, type InvestigationBriefInput, type InvestigationBriefReport } from '../services/api';

const empty = (role: InvestigationBriefInput['role']): InvestigationBriefInput => ({role,passage:'',publisher:'',url:'',published_on:''});
const field = 'w-full rounded-lg border bg-white p-2.5 text-sm';
const secondary = 'inline-flex items-center justify-center gap-2 rounded-lg border bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50';
const states: Record<InvestigationBriefReport['parts'][number]['state'], {label:string;style:string}> = {
  conflicting_candidates:{label:'Conflicting candidates',style:'bg-amber-100 text-amber-900'},
  support_candidates_only:{label:'Support wording only',style:'bg-emerald-50 text-emerald-800'},
  contradiction_candidates_only:{label:'Challenge wording only',style:'bg-rose-50 text-rose-800'},
  insufficient:{label:'Insufficient alignment',style:'bg-slate-100 text-slate-700'},
};
const stages = [
  {name:'Claim findings',icon:ClipboardList}, {name:'Evidence registry',icon:FileSearch},
  {name:'Discovery trace',icon:Route}, {name:'Review & export',icon:ShieldCheck},
];
const pretty = (s:string) => s.replaceAll('_',' ');
const priorityText = {seed:'Initial evidence',discovered:'Prioritized from pool',not_prioritized:'Not prioritized · still audited'};
type Part = InvestigationBriefReport['parts'][number];

function Coverage({part}:{part:Part}) {
  const initial=part.discovery_initial, final=part.discovery_final;
  return <div className="space-y-1.5">
    <div className="flex flex-wrap justify-between gap-2 text-xs text-slate-600"><span>Claim terms observed in prioritized passages</span><strong className="text-slate-800">{initial.matched} → {final.matched} / {final.total}</strong></div>
    <div className="relative h-2 rounded-full bg-slate-100 overflow-hidden" role="img" aria-label={`Prioritized lexical coverage went from ${initial.matched} to ${final.matched} out of ${final.total} terms`}>
      <div className="absolute inset-y-0 left-0 bg-blue-400" style={{width:`${final.total?100*final.matched/final.total:0}%`}}/>
      <div className="absolute inset-y-0 left-0 bg-blue-800" style={{width:`${initial.total?100*initial.matched/initial.total:0}%`}}/>
    </div>
    <p className="text-xs text-slate-500 break-words">{final.missing_terms.length?`Missing terms: ${final.missing_terms.join(', ')}`:'No missing searchable terms. This does not establish the claim.'}</p>
  </div>;
}

export function InvestigationBrief(){
  const [mode,setMode]=useState<'demo'|'submitted'>('demo');
  const [claim,setClaim]=useState('');
  const [anchors,setAnchors]=useState('');
  const [records,setRecords]=useState<InvestigationBriefInput[]>([empty('seed')]);
  const [report,setReport]=useState<InvestigationBriefReport>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [stage,setStage]=useState(0);
  const [partId,setPartId]=useState('C1');
  const [evidenceId,setEvidenceId]=useState('E1');
  const anchorList=anchors.split('\n').map(a=>a.trim()).filter(Boolean);
  const parts=claim.split(/[;\n]+/).filter(s=>s.trim());
  const invalid=mode==='submitted'&&(!parts.length||parts.length>4||anchorList.length>8||anchorList.some(a=>a.length>100)||records.some(r=>!r.passage.trim()));
  function clear(){setReport(undefined);setError('');setStage(0);}
  function edit(index:number,key:keyof InvestigationBriefInput,value:string){
    clear();setRecords(old=>old.map((r,i)=>i===index?{...r,[key]:value}:r));
  }
  async function run(){
    clear();setBusy(true);
    try{
      const result=await runInvestigationBrief(mode==='demo'?{mode}:{mode,claim,records,anchors:anchorList});
      setReport(result);setPartId(result.parts[0].id);setEvidenceId(result.records[0].id);
    }catch(e){setError(e instanceof Error?e.message:'Investigation unavailable. Check the backend and retry.');}
    finally{setBusy(false);}
  }
  function focusEvidence(part:string,id:string){setPartId(part);setEvidenceId(id);setStage(1);}
  function download(){
    if(!report)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download=`originx-${report.mode==='demo'?'fictional-':'submitted-'}brief-${report.report_sha256.slice(0,12)}.json`;a.click();
    window.setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const part=report?.parts.find(p=>p.id===partId);
  const evidence=report?.records.find(e=>e.id===evidenceId);
  const audit=part?.rows.find(r=>r.evidence_id===evidenceId);
  return <div className="min-h-screen bg-slate-50 text-slate-900">
    <Sidebar/>
    <main className="ml-64 max-w-[1540px] space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div><div className="flex items-center gap-2 text-sm font-medium text-blue-700"><ListChecks size={18}/> Investigation brief</div>
          <h1 className="mt-2 text-3xl md:text-4xl font-semibold">From a claim to a traceable review.</h1>
          <p className="mt-2 text-sm text-slate-600 max-w-2xl">Investigate a collection once. Follow the same evidence through discovery, wording checks, gaps and an exportable review brief.</p>
        </div>
        <Link to="/demo" className={secondary}>Explore the media & narrative demo <ArrowRight size={16}/></Link>
      </header>
      <section className="rounded-2xl border bg-white p-5 sm:p-6 space-y-4" aria-label="Investigation input">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">Start an investigation</h2>
          <div className="flex flex-wrap rounded-lg border bg-slate-50 p-1 gap-1" aria-label="Investigation mode">
            {(['demo','submitted'] as const).map(v=><button key={v} disabled={busy} onClick={()=>{if(v!==mode){clear();setMode(v);}}} aria-pressed={mode===v} className={`rounded-md px-3 py-2 text-sm font-medium ${mode===v?'bg-white shadow-sm text-blue-700':'text-slate-600'}`}>{v==='demo'?'Fictional demo':'My evidence'}</button>)}
          </div>
        </div>
        {mode==='demo'?<div className="rounded-xl border border-blue-100 bg-blue-50 p-4 space-y-2">
          <div className="flex items-center gap-2 text-sm font-semibold text-blue-900"><FlaskConical size={18}/> Fictional city maintenance bulletin</div>
          <p className="text-sm text-slate-700">A 2-hour road closure, a 150-minute training session and a 24-hour library closure are circulated together. Six fictional observations include a duplicate, a conflicting notice, a related but incomplete item and unrelated text.</p>
          <p className="text-xs text-blue-900">Fixed fictional records, not actual city news. No API keys, AI model or database needed.</p>
        </div>:<fieldset disabled={busy} className="space-y-4">
          <div><label htmlFor="brief-claim" className="block text-sm font-medium mb-1">Claim or claim parts</label><textarea id="brief-claim" maxLength={2000} rows={3} className={field} value={claim} onChange={e=>{clear();setClaim(e.target.value);}} placeholder="Separate up to four claim parts with semicolons or new lines."/><p className="text-xs text-slate-500">{parts.length}/4 parts · {claim.length}/2,000 characters</p></div>
          <div><label htmlFor="brief-anchors" className="block text-sm font-medium mb-1">Entity names to check (optional)</label><textarea id="brief-anchors" className={field} rows={2} maxLength={808} value={anchors} onChange={e=>{clear();setAnchors(e.target.value);}} placeholder="One literal name from the claim per line (up to 8)."/></div>
          <p className="text-sm text-slate-600">Mark an excerpt as initial evidence or a candidate for local discovery. All supplied excerpts are audited, even if not prioritized. The server does not fetch source URLs or persist these submissions.</p>
          {records.map((r,i)=><div className="rounded-xl border p-3 space-y-3" key={i}>
            <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-medium text-sm">Source record {i+1}</h3><div className="flex items-center gap-2"><label className="sr-only" htmlFor={`brief-role-${i}`}>Role for record {i+1}</label><select id={`brief-role-${i}`} value={r.role} onChange={e=>edit(i,'role',e.target.value)} className="rounded-md border p-1.5 text-xs"><option value="seed">Initial evidence</option><option value="candidate">Candidate pool</option></select><button aria-label={`Remove record ${i+1}`} disabled={records.length===1} className="p-2 disabled:opacity-40" onClick={()=>{clear();setRecords(old=>old.filter((_,j)=>i!==j));}}><Trash2 size={16}/></button></div></div>
            <label htmlFor={`brief-passage-${i}`} className="block text-xs font-medium">Exact passage {i+1}</label><textarea id={`brief-passage-${i}`} className={field} maxLength={2000} rows={3} value={r.passage} onChange={e=>edit(i,'passage',e.target.value)}/>
            <details className="text-sm"><summary className="cursor-pointer text-slate-600">Source metadata (optional, unverified)</summary><div className="mt-2 grid sm:grid-cols-2 gap-3">
              <label className="space-y-1"><span className="text-xs">Publisher</span><input className={field} maxLength={200} value={r.publisher} onChange={e=>edit(i,'publisher',e.target.value)}/></label>
              <label className="space-y-1"><span className="text-xs">Publication date</span><input type="date" className={field} value={r.published_on} onChange={e=>edit(i,'published_on',e.target.value)}/></label>
              <label className="sm:col-span-2 space-y-1"><span className="text-xs">Source URL (not fetched)</span><input className={field} maxLength={1800} value={r.url} onChange={e=>edit(i,'url',e.target.value)}/></label>
            </div></details>
          </div>)}
          <button disabled={records.length===12} className={secondary} onClick={()=>{clear();setRecords(old=>[...old,empty('candidate')]);}}><Plus size={16}/> Add source ({records.length}/12)</button>
        </fieldset>}
        <div className="flex flex-wrap gap-3 items-center"><button className="primary-button disabled:opacity-50" disabled={busy||invalid} onClick={()=>void run()}>{busy?<Loader2 size={17} className="animate-spin"/>:<ArrowRight size={17}/>} {busy?'Investigating…':report?'Run again':mode==='demo'?'Run fictional investigation':'Investigate my evidence'}</button><span role="status" className="text-xs text-slate-500">{busy?'Reviewing the bounded collection on the backend…':report?'Investigation complete · no factual verdict':'Offline analysis on the server'}</span></div>
        {error&&<p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
      </section>
      {report&&<section className="space-y-4" aria-label="Investigation results">
        <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-xl font-semibold">Investigation results</h2><span className="text-xs font-semibold text-slate-600">{report.mode==='demo'?'FICTIONAL RESULTS':'SUBMITTED PASSAGES · UNVERIFIED'}</span></div>
        <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">{[
          {label:'Source records',value:report.coverage.input_records,sub:`${report.coverage.normalized_copies} normalized copy/copies`},
          {label:'Distinct passages',value:report.coverage.unique_passages,sub:`${report.coverage.prioritized_passages} prioritized`},
          {label:'Claim–passage checks',value:report.coverage.audited_pairs,sub:'Full collection'},
          {label:'Conflict / insufficient parts',value:report.coverage.conflicting_parts+report.coverage.insufficient_parts,sub:'Conflict or insufficient alignment'},
        ].map(m=><div className="rounded-xl border bg-white p-4" key={m.label}><p className="text-xs text-slate-500">{m.label}</p><strong className="block text-3xl mt-1">{m.value}</strong><p className="mt-1 text-xs text-slate-500">{m.sub}</p></div>)}</div>
        <nav aria-label="Brief stages" className="grid grid-cols-2 xl:grid-cols-4 gap-2">{stages.map((s,i)=><button key={s.name} aria-pressed={stage===i} onClick={()=>setStage(i)} className={`flex items-center gap-2 rounded-xl border p-3 text-left text-sm font-medium ${stage===i?'bg-blue-50 border-blue-400 text-blue-800':'bg-white text-slate-600'}`}><s.icon size={18} className="shrink-0"/>{s.name}</button>)}</nav>
        {stage===0&&<div className="space-y-3">{report.parts.map(p=><article key={p.id} className="rounded-xl border bg-white p-5 space-y-3">
          <div className="flex flex-wrap items-center gap-2"><span className="font-mono text-xs text-slate-500">{p.id}</span><span className={`rounded-full px-3 py-1 text-xs font-medium ${states[p.state].style}`}>{states[p.state].label}</span></div>
          <h3 className="text-lg font-semibold break-words">{p.claim}</h3>
          <Coverage part={p}/>
          <div className="flex flex-wrap gap-2 items-center text-xs">{p.support_ids.map(id=><button key={id} className="rounded-md bg-emerald-50 border border-emerald-200 text-emerald-800 p-2" onClick={()=>focusEvidence(p.id,id)}>{id} · Support candidate</button>)}{p.challenge_ids.map(id=><button key={id} className="rounded-md bg-rose-50 border border-rose-200 text-rose-800 p-2" onClick={()=>focusEvidence(p.id,id)}>{id} · Challenge candidate</button>)}<span className="text-slate-500">{p.insufficient_count} insufficient alignment</span></div>
          {p.opposing_candidates.some(c=>c.direct_reciprocal_conflict)&&<p className="text-xs text-amber-800">Opposing excerpts also conflict under reciprocal wording rules. Verify original context.</p>}
          <div className="rounded-md bg-slate-50 p-3 text-sm"><strong>Next action: </strong>{p.next_action}</div>
          <button className="text-sm text-blue-700 font-medium" onClick={()=>focusEvidence(p.id,p.support_ids[0]||p.challenge_ids[0]||report.records[0].id)}>Inspect evidence for {p.id} →</button>
        </article>)}</div>}
        {stage===1&&part&&evidence&&audit&&<div className="grid xl:grid-cols-[minmax(0,1fr)_minmax(0,2fr)] gap-4">
          <aside className="rounded-xl border bg-white p-4 space-y-3">
            <label htmlFor="brief-part" className="text-sm font-medium">Compare claim part</label><select id="brief-part" className={field} value={partId} onChange={e=>setPartId(e.target.value)}>{report.parts.map(p=><option key={p.id} value={p.id}>{p.id} · {p.claim.slice(0,75)}</option>)}</select>
            <p className="text-xs text-slate-600">Choose an evidence ID. Every normalized group has been audited against every claim part.</p>
            {report.records.map(e=>{const row=part.rows.find(r=>r.evidence_id===e.id)!;return <button key={e.id} onClick={()=>setEvidenceId(e.id)} aria-pressed={evidenceId===e.id} className={`block text-left rounded-lg border p-3 w-full space-y-1 ${evidenceId===e.id?'bg-blue-50 border-blue-400':'bg-white'}`}><div className="flex justify-between gap-2"><strong className="text-sm">{e.id}</strong><span className="text-xs text-slate-500">{e.observations.length} record(s)</span></div><p className="text-sm line-clamp-2 break-words">{e.passage}</p><p className="text-xs text-slate-600">{priorityText[e.priority]} · {reasoningLabels[row.relation.label].label}</p></button>;})}
          </aside>
          <article className="min-w-0 rounded-xl border bg-white p-5 space-y-4" aria-label="Selected evidence">
            <div><h3 className="text-lg font-semibold">{evidence.id} · {priorityText[evidence.priority]}</h3><p className="text-xs text-slate-500 mt-1">Comparing with {part.id} · Collection lexical rank {audit.relevance_rank??'unranked'}</p></div>
            <p className="text-sm text-slate-600 break-words">{part.claim}</p><blockquote className="border-l-4 border-blue-300 bg-slate-50 p-3 whitespace-pre-wrap break-words">{evidence.passage}</blockquote>
            <ReasoningResult result={audit.relation}/>
            <div className="rounded-lg border p-3 space-y-2 text-sm">
              <h4 className="font-medium">Exact scope cues</h4>
              <p className="text-xs text-slate-600">Literal cues, not identity or event verification. Offsets are Unicode code points.</p>
              {audit.matched_spans.length>0&&<p className="break-words">Matched excerpt terms: {audit.matched_spans.map(s=>s.text).join(' · ')}</p>}
              {audit.entities.map(a=><p key={a.anchor} className="break-words">Entity: {a.anchor} → {a.match?`“${a.match.text}” [${a.match.start}–${a.match.end})`:'not found literally'}</p>)}
              {audit.dates.map((d,i)=><p key={i} className="break-words">Date: “{d.claim.text}” · {pretty(d.status)}{d.matches.map(m=>` · “${m.text}”`).join('')}</p>)}
              {audit.numbers.map((n,i)=><p key={i} className="break-words">Number: “{n.claim.text}” · {pretty(n.status)}{[...n.matches,...n.other_literals].map(m=>` · “${m.text}” [${m.start}–${m.end})`).join('')}</p>)}
              {audit.quotes.map((q,i)=><p key={i} className="break-words">Quote: “{q.claim_quote.text}” · {pretty(q.status)}{q.match?` · “${q.match.text}”`:''}</p>)}
              {!!audit.scope_markers.length&&<p className="text-amber-800 break-words">Review cues: {audit.scope_markers.map(pretty).join(', ')}</p>}
            </div>
            <details className="rounded-lg border p-3" open={evidence.observations.length>1}><summary className="cursor-pointer font-medium text-sm">Original observations ({evidence.observations.length})</summary><p className="text-xs text-slate-500 mt-2">Normalized copies count once. Metadata is supplied, not independently authenticated.</p>{evidence.observations.map(o=><div key={o.record_number} className="border-t mt-3 pt-3 space-y-1 text-sm"><p className="font-medium break-words">Record {o.record_number} · {o.publisher||'Unspecified publisher'}</p><p className="text-xs text-slate-500">{pretty(o.role)}{o.published_on?` · ${o.published_on}`:''}</p><p className="whitespace-pre-wrap break-words">{o.exact_text}</p>{o.submitted_url&&<p className="text-xs break-all">Submitted URL: {o.submitted_url}</p>}<p className="font-mono text-xs text-slate-500 break-all">SHA-256: {o.exact_sha256}</p></div>)}</details>
          </article>
        </div>}
        {stage===2&&<div className="rounded-xl border bg-white p-5 space-y-4"><h3 className="text-lg font-semibold">Bounded local discovery</h3><p className="text-sm text-slate-600">Only supplied candidate passages are searched. These research questions do not enter evidence. All other passages remain in the full audit.</p>{report.discovery_trace.map(t=><article key={t.id} className="rounded-lg border p-3 space-y-2"><div className="flex flex-wrap justify-between gap-2 text-xs text-slate-600"><strong>{t.id} · {t.part_id} · Round {t.round}</strong><span>{pretty(t.status)}</span></div><p className="text-sm break-words">{t.question}</p><p className="text-xs text-slate-600 break-words">{t.before.matched} → {t.after.matched} of {t.after.total} claim terms · {pretty(t.strategy)}</p><div className="flex flex-wrap gap-2">{t.evidence_ids.map(id=><button key={id} className={secondary} onClick={()=>focusEvidence(t.part_id,id)}>Inspect {id}</button>)}{!t.evidence_ids.length&&<span className="text-xs text-slate-500">No new selected passages.</span>}</div></article>)}</div>}
        {stage===3&&<div className="rounded-xl border bg-white p-5 space-y-4"><h3 className="text-lg font-semibold">Investigator handoff</h3><p className="text-sm text-slate-600">All claim parts require human verification. Export the complete source observations, scope cues, discovery trace, method versions and follow-up actions.</p><ul className="space-y-2">{report.parts.map(p=><li key={p.id} className="rounded-lg bg-slate-50 p-3 text-sm break-words"><strong>{p.id} · {states[p.state].label}</strong><p>{p.next_action}</p><p className="text-xs text-slate-500 mt-1">{p.discovery_question}</p></li>)}</ul><div className="rounded-lg border p-3 space-y-1"><p className="text-sm font-medium">Content fingerprint (SHA-256)</p><p className="font-mono text-xs break-all">{report.report_sha256}</p><p className="text-xs text-slate-500">Detects content changes using canonical JSON; not a digital signature or proof of authenticity.</p></div><div className="flex flex-wrap gap-3"><button className="primary-button" onClick={download}><Download size={17}/> Export investigation brief</button><Link className={secondary} to="/investigations">Open private reviewer workspace <ArrowRight size={16}/></Link></div><p className="text-xs text-slate-500">This report is not automatically saved or transferred to the private workspace. Review and redact sensitive content before sharing.</p></div>}
        <div className="flex justify-end">{stage<3&&<button className="primary-button" onClick={()=>setStage(stage+1)}>Next: {stages[stage+1].name} <ArrowRight size={16}/></button>}</div>
        <details className="rounded-xl border bg-white p-4"><summary className="cursor-pointer font-medium text-sm">Methods and limitations</summary><ul className="list-disc pl-5 mt-3 text-sm text-slate-600 space-y-1">{report.limitations.map(l=><li key={l}>{l}</li>)}</ul></details>
      </section>}
    </main>
  </div>;
}
