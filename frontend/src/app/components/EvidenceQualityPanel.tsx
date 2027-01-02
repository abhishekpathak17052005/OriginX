import { useState } from 'react';
import { ShieldCheck, Plus, Trash2, Download, ScanText, Loader2, AlertTriangle } from 'lucide-react';
import { ReasoningResult } from './ReasoningResult';
import { runEvidenceQuality, runInvestigationSemanticReview, type EvidenceQualityInput, type EvidenceQualityReport, type InvestigationAgentReport, type QualitySpan, type QualityRow, type SemanticReviewReport } from '../services/api';
import benchmark from '../data/evidenceQualityReport.json';

const empty=():EvidenceQualityInput=>({passage:'',publisher:'',url:'',published_on:''});
const friendly=(v:string)=>v.replaceAll('_',' ');
const safeLink=(value:string|null)=>{try{const u=new URL(value||'');return ['http:','https:'].includes(u.protocol)&&!u.username&&!u.password?u.href:null;}catch{return null;}};
function Span({span}:{span:QualitySpan}) {
  return <span className="break-words"><mark className="rounded bg-amber-100 text-slate-900">{span.text}</mark> <span className="text-xs text-slate-500">[{span.start}–{span.end})</span></span>;
}
function Cues({row}:{row:QualityRow}){
  return <div className="space-y-3 text-sm">
    <div className="rounded-lg border p-3 space-y-1">
      <h5 className="font-semibold">Lexical relevance</h5>
      <p>{row.lexical.matched.length} matched terms · {row.lexical.missing.length} absent terms</p>
      {!!row.lexical.missing.length&&<p className="text-xs text-slate-600 break-words">Absent: {row.lexical.missing.join(', ')}. Paraphrases may not use these words.</p>}
      {!!row.scope_markers.length&&<p className="text-xs text-amber-800">Review cues: {row.scope_markers.map(friendly).join(', ')}</p>}
    </div>
    <div className="rounded-lg border p-3 space-y-2">
      <h5 className="font-semibold">Entity anchors</h5>
      {!row.entities.length&&<p className="text-slate-500 text-xs">No explicit anchors selected for this claim part.</p>}
      {row.entities.map(e=><div className="flex flex-wrap items-baseline gap-2" key={e.anchor}><span className="font-medium break-words">{e.anchor}</span>{e.match?<span><Span span={e.match}/> · literal mention</span>:<span className="text-amber-800">Not found literally</span>}</div>)}
      <p className="text-xs text-slate-500">Name matches are not identity verification.</p>
    </div>
    <div className="rounded-lg border p-3 space-y-2">
      <h5 className="font-semibold">Temporal context</h5>
      {!row.dates.length&&<p className="text-xs text-slate-500">No supported explicit/relative date cue identified in the claim.</p>}
      {row.dates.map((r,i)=><div className="space-y-1 border-t pt-2" key={i}><p><Span span={r.claim}/> · <span className="text-slate-600">{friendly(r.status)}</span></p>{r.matches.map(m=><p key={m.start} className="text-xs">Passage: <Span span={m}/></p>)}</div>)}
      {!!row.passage_dates.length&&<p className="text-xs text-slate-600 break-words">Passage date cues: {row.passage_dates.map(d=>d.text+(d.value?' ('+d.value+')':' · '+friendly(d.kind))).join(' · ')}</p>}
      {row.publication_dates.map(p=><div key={p.record_number} className="text-xs bg-slate-50 rounded p-2"><p>Record {p.record_number}: supplied publication date {p.published_on}</p>{p.relative_to_claim_dates.map((d,i)=><p key={i}>{d.order} claim date mention {d.claim_date}; not an event-date judgment.</p>)}</div>)}
      {(row.cue_counts.dates>12||row.cue_counts.claim_dates>12)&&<p className="text-xs text-amber-800">Date cue display capped at 12 per field.</p>}
    </div>
    <div className="rounded-lg border p-3 space-y-2">
      <h5 className="font-semibold">Numerical wording</h5>
      {!row.numbers.length&&<p className="text-xs text-slate-500">No supported numeric literal identified in the claim.</p>}
      {row.numbers.map((r,i)=><div key={i} className="border-t pt-2 space-y-1"><p><Span span={r.claim}/> · {friendly(r.status)}</p>
        {r.matches.map((m,j)=><p className="text-xs" key={j}>Same literal: <Span span={m}/></p>)}
        {r.other_literals.map((m,j)=><p className="text-xs text-amber-800" key={j}>Other comparable literal: <Span span={m}/></p>)}
      </div>)}
      {!!row.passage_numbers.length&&<p className="text-xs text-slate-600 break-words">Passage literals: {row.passage_numbers.map(n=>n.text).join(' · ')}</p>}
      {(row.cue_counts.numbers>12||row.cue_counts.claim_numbers>12)&&<p className="text-xs text-amber-800">Numeric cue display capped at 12 per field.</p>}
      <p className="text-xs text-slate-500">Literal differences may refer to different quantities. See passage-only typed reasoning below.</p>
    </div>
    <div className="rounded-lg border p-3 space-y-2">
      <h5 className="font-semibold">Quotation context</h5>
      {!row.quotes.length&&<p className="text-xs text-slate-500">No supported double-quoted claim wording detected.</p>}
      {row.quotes.map((q,i)=><div key={i} className="border-t pt-2 space-y-2"><p>Claim: <Span span={q.claim_quote}/> · {friendly(q.status)}</p>{q.match&&<p>Passage: <Span span={q.match}/></p>}{q.context&&<blockquote className="border-l-2 pl-3 text-slate-600 whitespace-pre-wrap break-words">{q.context.text}</blockquote>}</div>)}
      {row.cue_counts.claim_quotes>4&&<p className="text-xs text-amber-800">Quote cue display capped at four.</p>}
      <p className="text-xs text-slate-500">Verbatim wording, partial overlap or nearby context cannot verify the speaker or intent.</p>
    </div>
    <div className="rounded-lg border p-3 space-y-2"><h5 className="font-semibold">Separate passage-only relation</h5><ReasoningResult result={row.relation}/></div>
  </div>;
}

export function EvidenceQualityPanel({investigation}:{investigation?:InvestigationAgentReport}){
  const [claim,setClaim]=useState('');
  const [anchors,setAnchors]=useState('');
  const [records,setRecords]=useState<EvidenceQualityInput[]>([empty()]);
  const [fictional,setFictional]=useState(false);
  const [report,setReport]=useState<EvidenceQualityReport>();
  const [semantic,setSemantic]=useState<SemanticReviewReport>();
  const [busy,setBusy]=useState(false);
  const [modelBusy,setModelBusy]=useState(false);
  const [error,setError]=useState('');
  const [modelError,setModelError]=useState('');
  const disabled=busy||modelBusy;
  const anchorList=anchors.split('\n').map(v=>v.trim()).filter(Boolean);
  const parts=claim.split(/[;\n]+/).filter(t=>t.trim());
  const invalid=!parts.length||parts.length>4||anchorList.length>8||anchorList.some(a=>a.length>100)||records.some(r=>!r.passage.trim());
  function clear(){setReport(undefined);setSemantic(undefined);setError('');setModelError('');}
  function edit(i:number,key:keyof EvidenceQualityInput,value:string){clear();setRecords(prev=>prev.map((r,j)=>i===j?{...r,[key]:value}:r));}
  function demo(){
    clear();setFictional(true);
    setClaim('The North Bridge reopened on 12 January 2026, spans 2 km, and the mayor said “safety inspection results are final”.; The road will be closed for 2 hours tomorrow for maintenance.');
    setAnchors('North Bridge\nroad');
    setRecords([
      {...empty(),passage:'The North Bridge reopened on 2026-01-12 and spans 2 km. The mayor stated “safety inspection results are final”.',publisher:'Fictional council notice',published_on:'2026-01-13'},
      {...empty(),passage:'The South Bridge reopened on 2026-01-15 and spans 3 km. The mayor stated “safety inspection results are not final”.',publisher:'Fictional bulletin'},
      {...empty(),passage:'The road will be closed for 2 hours tomorrow for maintenance.',publisher:'Fictional transport desk'},
      {...empty(),passage:'The road will be closed for 3 hours tomorrow for maintenance.',publisher:'Fictional revised notice'},
    ]);
  }
  function copyInvestigation(){
    if(!investigation)return;
    clear();setFictional(investigation.mode==='demo');setClaim(investigation.claim);setAnchors('');
    setRecords(investigation.evidence.length?investigation.evidence.slice(0,12).map(e=>({...empty(),passage:e.text,publisher:e.observations[0]?.publisher||'',url:e.observations[0]?.url||''})):[empty()]);
  }
  async function run(){
    clear();setBusy(true);
    try{setReport(await runEvidenceQuality(claim,records,anchorList));}
    catch(e){setError(e instanceof Error?e.message:'Evidence audit unavailable.');}
    finally{setBusy(false);}
  }
  async function model(){
    if(!report)return;
    setSemantic(undefined);setModelError('');setModelBusy(true);
    try{setSemantic(await runInvestigationSemanticReview(report.claim,report.records.map(r=>r.passage)));}
    catch(e){setModelError(e instanceof Error?e.message:'Local model unavailable.');}
    finally{setModelBusy(false);}
  }
  function download(){
    if(!report)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify({fictional,...report,semantic_review:semantic||null},null,2)],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download='originx-evidence-quality.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <section id="evidence-quality" className="ox-card p-5 space-y-5">
    <div className="flex items-center gap-2"><ShieldCheck size={20} className="text-blue-700"/><h2 className="text-lg font-semibold">Evidence quality and scope audit</h2></div>
    <p className="text-sm text-slate-600">Inspect literal entity, date, quantity and quotation cues alongside passage-only reasoning. A matching cue is not verified evidence.</p>
    <div className="flex flex-wrap gap-2">
      <button disabled={disabled} className="rounded-lg border px-3 py-2 text-sm" onClick={demo}>Load fictional scope example</button>
      {investigation&&<button disabled={disabled} className="rounded-lg border px-3 py-2 text-sm" onClick={copyInvestigation}>Copy current investigation (first 12 passages)</button>}
      <button disabled={disabled} className="rounded-lg border px-3 py-2 text-sm" onClick={()=>{clear();setClaim('');setAnchors('');setRecords([empty()]);setFictional(false);}}>Clear</button>
    </div>
    {fictional&&<p className="bg-amber-50 text-amber-900 text-sm rounded-lg p-2">Fictional example, not real evidence.</p>}
    <label htmlFor="quality-claim" className="block text-sm font-medium">Claim (up to four parts separated by semicolons or new lines)</label>
    <textarea id="quality-claim" disabled={disabled} className="w-full rounded-xl border bg-slate-50 p-3" maxLength={2000} rows={3} value={claim} onChange={e=>{clear();setClaim(e.target.value);}}/>
    <label htmlFor="quality-anchors" className="block text-sm font-medium">Entity anchors (optional, one literal name or identifier per line)</label>
    <textarea id="quality-anchors" disabled={disabled} maxLength={820} className="w-full rounded-xl border bg-slate-50 p-3" rows={2} value={anchors} onChange={e=>{clear();setAnchors(e.target.value);}} placeholder="North Bridge"/>
    <p className="text-xs text-slate-500">{anchorList.length}/8 anchors. Each must appear in a claim part; no automatic identity resolution.</p>
    {records.map((r,i)=><div className="space-y-3 rounded-xl border p-3" key={i}>
      <div className="flex justify-between items-center"><h3 className="font-medium text-sm">Evidence {i+1}</h3><button className="p-2 disabled:opacity-40" disabled={disabled||records.length===1} aria-label={`Remove evidence ${i+1}`} onClick={()=>{clear();setRecords(prev=>prev.filter((_,j)=>i!==j));}}><Trash2 size={16}/></button></div>
      <label className="block text-xs text-slate-600" htmlFor={`quality-passage-${i}`}>Exact source passage</label>
      <textarea id={`quality-passage-${i}`} disabled={disabled} className="w-full rounded-lg border p-2 text-sm" rows={3} maxLength={2000} value={r.passage} onChange={e=>edit(i,'passage',e.target.value)}/>
      <div className="grid sm:grid-cols-2 gap-3">
        <div><label className="block text-xs text-slate-600" htmlFor={`quality-publisher-${i}`}>Publisher (unverified, optional)</label><input id={`quality-publisher-${i}`} disabled={disabled} maxLength={200} className="w-full rounded-lg border p-2 text-sm" value={r.publisher} onChange={e=>edit(i,'publisher',e.target.value)}/></div>
        <div><label className="block text-xs text-slate-600" htmlFor={`quality-date-${i}`}>Publication date (optional)</label><input type="date" id={`quality-date-${i}`} disabled={disabled} className="w-full rounded-lg border p-2 text-sm" value={r.published_on} onChange={e=>edit(i,'published_on',e.target.value)}/></div>
      </div>
      <label className="block text-xs text-slate-600" htmlFor={`quality-url-${i}`}>Source URL (optional, not fetched)</label>
      <input id={`quality-url-${i}`} disabled={disabled} maxLength={1800} className="w-full rounded-lg border p-2 text-sm" value={r.url} onChange={e=>edit(i,'url',e.target.value)}/>
    </div>)}
    <div className="flex flex-wrap gap-2">
      <button disabled={disabled||records.length===12} className="rounded-lg border px-3 py-2 flex gap-2 items-center text-sm disabled:opacity-40" onClick={()=>{clear();setRecords(prev=>[...prev,empty()]);}}><Plus size={16}/> Add evidence ({records.length}/12)</button>
      <button disabled={disabled||invalid} className="primary-button" onClick={()=>void run()}>{busy?<Loader2 className="animate-spin" size={16}/>:<ScanText size={16}/>} {busy?'Auditing…':'Audit evidence quality'}</button>
    </div>
    {error&&<p role="alert" className="bg-red-50 rounded-lg p-3 text-sm text-red-800">{error}</p>}
    {report&&<div className="space-y-4" aria-live="polite">
      <div className="flex flex-wrap justify-between items-center gap-2"><h3 className="font-semibold">Scope audit report</h3><button onClick={download} className="rounded-lg border px-3 py-2 flex gap-2 items-center text-sm"><Download size={16}/> Export JSON</button></div>
      <p className="text-sm text-slate-600">{report.unique_passages} distinct normalized passages from {report.input_records} records. Representative text audited; other normalized copies retain exact observations below.</p>
      {report.parts.map(part=><article key={part.id} className="space-y-3">
        <h4 className="font-semibold break-words">{part.id} · {part.claim}</h4>
        {!!part.opposing_candidates.length&&<div className="rounded-lg bg-amber-50 border border-amber-200 p-3 text-sm space-y-2"><p className="flex gap-2 items-center font-medium text-amber-900"><AlertTriangle size={17}/> Opposing relation candidates</p>{part.opposing_candidates.map(c=><div key={c.support_id+'-'+c.challenge_id} className="text-amber-900 text-xs"><a href={`#quality-${part.id}-${c.support_id}`} className="underline">{c.support_id}</a> vs <a className="underline" href={`#quality-${part.id}-${c.challenge_id}`}>{c.challenge_id}</a>: {c.direct_reciprocal_conflict?'Reciprocal passage-only conflict candidate':'Direct conflict not established by both rules'}. {friendly(c.forward_rule)} / {friendly(c.reverse_rule)}</div>)}<p className="text-xs">Resolve using original dated sources; not a factual verdict.</p></div>}
        {part.rows.map(row=>{
          const record=report.records.find(r=>r.id===row.evidence_id)!;
          return <details id={`quality-${part.id}-${row.evidence_id}`} key={row.evidence_id} className="rounded-lg border p-3">
            <summary className="cursor-pointer text-sm font-medium">{row.evidence_id} · {friendly(row.relation.label)} · {row.lexical.matched.length} matching terms</summary>
            <div className="space-y-3 mt-3"><p className="whitespace-pre-wrap break-words text-sm">{record.passage}</p><Cues row={row}/></div>
          </details>;
        })}
      </article>)}
      <div className="rounded-lg border bg-slate-50 p-3 space-y-2">
        <h4 className="font-medium text-sm">Optional guarded local semantic review</h4>
        <p className="text-xs text-slate-600">Run the existing pinned model on up to 12 selected text pairs. Model hypotheses are separate from this audit, do not establish relevance or truth, and require a provisioned local model.</p>
        <button disabled={disabled} onClick={()=>void model()} className="rounded-lg bg-white border px-3 py-2 text-sm">{modelBusy?'Reviewing on local model…':'Run local second opinion'}</button>
        {modelError&&<p role="alert" className="text-xs text-red-800">{modelError}</p>}
        {semantic&&<div className="space-y-2 text-xs">
          <p>{semantic.status==='unavailable'?semantic.message:`${semantic.completed_pairs}/${semantic.total_pairs} text pairs reviewed; ${semantic.unselected_pairs} unreviewed.`}</p>
          {semantic.rows.map(r=><p key={r.part_id+r.evidence_id} className="break-words"><a href={`#quality-${r.part_id}-${r.evidence_id}`} className="underline text-blue-700">{r.part_id} / {r.evidence_id}</a> · {friendly(r.review_category)} · Forward: {r.forward.prediction||r.forward.status}</p>)}
        </div>}
      </div>
      <h4 className="font-semibold">Evidence register</h4>
      {report.records.map(r=><details className="rounded-lg border p-3 text-sm" key={r.id}><summary className="cursor-pointer font-medium">{r.id} · {r.observations.length} normalized observations</summary><p className="mt-2 text-xs text-slate-500 break-all">SHA-256: {r.normalized_sha256}</p>{r.observations.map(o=><div key={o.record_number} className="border-t pt-2 mt-2 space-y-1"><p className="text-xs">{o.publisher||'Publisher not supplied'} · {o.published_on||'Publication date not supplied'}</p>{safeLink(o.url)&&<a className="text-xs text-blue-700 underline break-all" href={safeLink(o.url)!} target="_blank" rel="noopener noreferrer">Open unverified source link</a>}<p className="whitespace-pre-wrap break-words text-xs">{o.exact_text}</p></div>)}</details>)}
      <details><summary className="cursor-pointer text-sm font-medium">Audit limitations</summary><ul className="list-disc pl-5 mt-2 text-xs space-y-1 text-slate-600">{report.limitations.map(l=><li key={l}>{l}</li>)}</ul></details>
    </div>}
    <div className="border-t pt-4 space-y-3">
      <h3 className="font-semibold">Public cue profile and controlled checks</h3>
      <p className="text-sm text-slate-600">{benchmark.records} previously exposed English public claim/passage pairs profiled; no gold quality labels. {benchmark.controlled_variants} fictional marker variants in public excerpts evaluated.</p>
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">{[
        ['Claims with explicit date',benchmark.observed_profile.claim_explicit_date],
        ['Claims with numeric literal',benchmark.observed_profile.claim_numeric_literal],
        ['Claims with direct quote',benchmark.observed_profile.claim_direct_quote],
        ['Pairs with shared date mention',benchmark.observed_profile.shared_absolute_date_mention],
        ['Quoted claims with verbatim wording',benchmark.observed_profile.at_least_one_verbatim_quote_in_passage],
        ['Controlled cue checks',Object.entries(benchmark.controlled_checks).filter(([k])=>k.endsWith('_passed')&&!k.startsWith('relation')).reduce((sum,[,v])=>sum+v,0)+'/'+Object.entries(benchmark.controlled_checks).filter(([k])=>k.endsWith('_checks')&&!k.startsWith('relation')).reduce((sum,[,v])=>sum+v,0)]
      ].map(([label,value])=><div key={label} className="rounded-lg border p-3"><p className="text-xs text-slate-600">{label}</p><p className="text-xl font-semibold">{value}</p></div>)}</div>
      <p className="text-xs text-slate-600">Controlled literal contracts are not real misinformation accuracy; no semantic model promotion.</p>
      <details><summary className="cursor-pointer text-sm font-medium">Research limitations</summary><ul className="list-disc pl-5 mt-2 text-xs space-y-1 text-slate-600">{benchmark.limitations.map(l=><li key={l}>{l}</li>)}</ul></details>
    </div>
  </section>;
}
