import {useEffect,useState} from 'react';
import {Users,RefreshCw,Download,LockKeyhole,ClipboardCheck,Trash2} from 'lucide-react';
import {ApiError,humanReviewCapabilities,listHumanReviews,createHumanReview,readHumanReview,submitHumanReview,deleteHumanReview,humanReviewMetrics,exportHumanReviews,type CaseDetail,type HumanReviewDetail,type HumanReviewSummary,type HumanReviewMetrics,type HumanReviewAssignment,type HumanJudgment} from '../services/api';

const field='w-full rounded-lg border bg-slate-50 p-2.5 text-sm';
const btn='rounded-lg border px-3 py-2 text-sm font-medium inline-flex gap-2 items-center disabled:opacity-50';
const human=(v:string)=>v.replaceAll('_',' ');
const roles={owner:'Coordinator',reviewer_a:'First-pass reviewer A',reviewer_b:'First-pass reviewer B',adjudicator:'Adjudicator'};
const dims=['entity','date','number','quotation'] as const;
const draft=()=>({relation:'',source_fidelity:'',language_fidelity:'',clarity:'',dimensions:{entity:'',date:'',number:'',quotation:''},rationale:'',independent:false,decision:''});
function JudgmentView({j}:{j:HumanJudgment}){
  return <div className="space-y-1 text-sm"><p><strong>{human(j.relation)}</strong>{j.decision?' · '+human(j.decision):''}</p><p className="text-xs text-slate-600">Source: {j.source_fidelity} · language: {j.language_fidelity} · clarity: {j.clarity}</p><p className="text-xs text-slate-600">{dims.map(d=>d+': '+human(j.dimensions[d])).join(' · ')}</p><p className="whitespace-pre-wrap break-words">{j.rationale}</p></div>;
}
function Choice({label,value,options,onChange,disabled}:{label:string;value:string;options:string[];onChange:(v:string)=>void;disabled:boolean}){
  return <label className="block text-xs space-y-1">{label}<select className={field} disabled={disabled} value={value} onChange={e=>onChange(e.target.value)}><option value="">Select…</option>{options.map(x=><option key={x} value={x}>{human(x)}</option>)}</select></label>;
}
function ReviewForm({detail,busy,onSubmit}:{detail:HumanReviewDetail;busy:boolean;onSubmit:(j:HumanJudgment)=>void}){
  const [d,setD]=useState(draft);
  const adjudicate=detail.role==='adjudicator';
  const valid=!!d.relation&&!!d.source_fidelity&&!!d.language_fidelity&&!!d.clarity&&dims.every(k=>!!d.dimensions[k])&&d.rationale.trim().length>=10&&d.independent&&(!adjudicate||!!d.decision);
  const retentionReady=d.relation!=='cannot_determine'&&d.source_fidelity==='verified'&&d.language_fidelity==='verified'&&d.clarity==='clear'&&!dims.some(k=>d.dimensions[k]==='uncertain');
  return <form className="space-y-3 rounded-xl border p-3" onSubmit={e=>{e.preventDefault();if(!valid||(adjudicate&&d.decision==='retain'&&!retentionReady))return;const {decision,...judgment}=d;if(!window.confirm('Submit and permanently lock this judgment?'))return;onSubmit({...judgment,...(adjudicate?{decision}:{}),independent:true} as HumanJudgment);}}>
    <h4 className="font-semibold">{adjudicate?'Resolve disagreement':'Independent first-pass judgment'}</h4>
    <p className="text-xs text-slate-600">Judge the passage’s textual relation, not whether the claim is true. Check the original cited source and language context. Use uncertain or cannot determine rather than guessing.</p>
    <div className="grid sm:grid-cols-2 gap-3">
      <Choice label="Evidence relation" value={d.relation} options={['entailment','contradiction','neutral','cannot_determine']} onChange={v=>setD(p=>({...p,relation:v}))} disabled={busy}/>
      <Choice label="Source fidelity" value={d.source_fidelity} options={['verified','issue','uncertain']} onChange={v=>setD(p=>({...p,source_fidelity:v}))} disabled={busy}/>
      <Choice label="Language fidelity" value={d.language_fidelity} options={['verified','issue','uncertain']} onChange={v=>setD(p=>({...p,language_fidelity:v}))} disabled={busy}/>
      <Choice label="Clarity" value={d.clarity} options={['clear','ambiguous']} onChange={v=>setD(p=>({...p,clarity:v}))} disabled={busy}/>
    </div>
    <p className="text-xs text-slate-600">Scope dimensions concern the evidence excerpt and claim. A mismatch can be a legitimate contradiction; not applicable means the dimension is absent.</p>
    <div className="grid sm:grid-cols-2 gap-3">{dims.map(k=><Choice key={k} label={human(k)} value={d.dimensions[k]} options={['aligned','mismatch','uncertain','not_applicable']} onChange={v=>setD(p=>({...p,dimensions:{...p.dimensions,[k]:v}}))} disabled={busy}/>)}</div>
    {adjudicate&&<Choice label="Adjudication decision" value={d.decision} options={['retain','exclude']} onChange={v=>setD(p=>({...p,decision:v}))} disabled={busy}/>}
    <label className="block text-xs space-y-1">Independent rationale (10–2,000 characters)<textarea className={field} rows={3} maxLength={2000} disabled={busy} value={d.rationale} onChange={e=>setD(p=>({...p,rationale:e.target.value}))}/></label>
    <label className="flex gap-2 items-start text-xs"><input type="checkbox" checked={d.independent} disabled={busy} onChange={e=>setD(p=>({...p,independent:e.target.checked}))}/><span>I am the assigned qualified reviewer. I judged the text and sources myself, without automated suggestions or peer answers for first pass. My judgment will be locked.</span></label>
    {adjudicate&&d.decision==='retain'&&!retentionReady&&<p className="text-xs text-amber-800">Retain requires verified source and language fidelity, clear relation, and no uncertain scope dimensions.</p>}
    <button className="primary-button" disabled={busy||!valid||(adjudicate&&d.decision==='retain'&&!retentionReady)}><LockKeyhole size={16}/> {busy?'Submitting…':'Submit and lock judgment'}</button>
  </form>;
}
function AssignmentForm({selected,busy,onAssign}:{selected:CaseDetail;busy:boolean;onAssign:(a:HumanReviewAssignment)=>void}){
  const [docId,setDocId]=useState('');
  const [start,setStart]=useState(0),[end,setEnd]=useState(0);
  const [language,setLanguage]=useState<HumanReviewAssignment['language']>('en');
  const [a,setA]=useState(''),[b,setB]=useState(''),[c,setC]=useState('');
  const [authorized,setAuthorized]=useState(false);
  const doc=selected.documents.find(d=>d.id===docId);
  const chars=Array.from(doc?.document.body||'');
  const excerpt=chars.slice(start,end).join('');
  const valid=['en','hi','mr','other'].includes(language)&&!!doc&&Number.isInteger(start)&&Number.isInteger(end)&&start>=0&&end<=chars.length&&end>start&&end-start<=2000&&!!excerpt.trim()&&[a,b,c].every(v=>v.trim().length>=3)&&new Set([a,b,c].map(v=>v.trim().toLowerCase())).size===3&&authorized;
  return <details className="rounded-xl border p-3"><summary className="cursor-pointer font-semibold text-sm">Assign frozen evidence excerpt for review</summary>
    <form className="mt-3 space-y-3" onSubmit={e=>{e.preventDefault();if(valid)onAssign({case_id:selected.id,case_version:selected.version,document_id:docId,start,end,language,reviewer_a:a,reviewer_b:b,adjudicator:c,authorized});}}>
      <p className="text-xs text-slate-600">The assigned accounts receive only the fixed case claim, selected excerpt and source metadata, not private case notes or other evidence. Use three distinct operator-provisioned analysts other than yourself.</p>
      <label className="block text-xs space-y-1">Saved source document<select className={field} value={docId} disabled={busy} onChange={e=>{const id=e.target.value;setDocId(id);setStart(0);const n=Array.from(selected.documents.find(d=>d.id===id)?.document.body||'').length;setEnd(n<=2000?n:0);setAuthorized(false);}}><option value="">Choose document…</option>{selected.documents.map(d=><option key={d.id} value={d.id}>{d.document.title||d.id.slice(0,8)}</option>)}</select></label>
      {doc&&<><label className="block text-xs space-y-1">Select text in the source (read only)<textarea readOnly className={field} rows={5} value={doc.document.body} onSelect={e=>{const t=e.currentTarget;if(t.selectionStart!==t.selectionEnd){setStart(Array.from(t.value.slice(0,t.selectionStart)).length);setEnd(Array.from(t.value.slice(0,t.selectionEnd)).length);setAuthorized(false);}}}/></label>
        <div className="grid grid-cols-2 gap-2"><label className="text-xs">Start (code points)<input type="number" min={0} max={chars.length} className={field} disabled={busy} value={start} onChange={e=>{setStart(Number(e.target.value));setAuthorized(false);}}/></label><label className="text-xs">End (exclusive)<input type="number" min={0} max={chars.length} className={field} disabled={busy} value={end} onChange={e=>{setEnd(Number(e.target.value));setAuthorized(false);}}/></label></div>
        <p className="text-xs text-slate-600">{Math.max(0,end-start)}/2,000 code points selected. Review this exact excerpt before sharing.</p><blockquote className="rounded bg-slate-50 p-2 text-xs max-h-40 overflow-auto whitespace-pre-wrap break-words">{excerpt||'No excerpt selected.'}</blockquote>
      </>}
      <Choice label="Review language" value={language} options={['en','hi','mr','other']} onChange={v=>{setLanguage(v as typeof language);setAuthorized(false);}} disabled={busy}/>
      <div className="grid sm:grid-cols-3 gap-2">{[['Reviewer A',a,setA],['Reviewer B',b,setB],['Adjudicator',c,setC]].map(([label,value,set])=><label key={String(label)} className="text-xs space-y-1">{String(label)}<input className={field} maxLength={48} disabled={busy} value={String(value)} onChange={e=>{(set as (v:string)=>void)(e.target.value);setAuthorized(false);}}/></label>)}</div>
      <label className="flex gap-2 items-start text-xs"><input type="checkbox" disabled={busy} checked={authorized} onChange={e=>setAuthorized(e.target.checked)}/><span>I have permission to share this exact claim and excerpt with the three assigned accounts. I will confirm their qualifications and independence.</span></label>
      <button disabled={busy||!valid||selected.state==='closed'} className="primary-button"><Users size={16}/> Create private assignment</button>
    </form>
  </details>;
}
export function HumanReviewPanel({token,selected,onUnauthorized}:{token:string;selected?:CaseDetail;onUnauthorized:()=>void}){
  const [status,setStatus]=useState('loading');
  const [items,setItems]=useState<HumanReviewSummary[]>([]);
  const [offset,setOffset]=useState<number|null>(null);
  const [detail,setDetail]=useState<HumanReviewDetail>();
  const [metrics,setMetrics]=useState<HumanReviewMetrics>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [caseOnly,setCaseOnly]=useState(false);
  const scope=caseOnly?selected?.id:undefined;
  function fail(e:unknown){if(e instanceof ApiError&&e.status===401)onUnauthorized();setError(e instanceof Error?e.message:'Review request failed.');}
  async function refresh(next=0){
    const result=await listHumanReviews(token,next,scope);
    setItems(old=>next?[...old,...result.items]:result.items);setOffset(result.next_offset);
    if(selected)setMetrics(await humanReviewMetrics(token,selected.id));else setMetrics(undefined);
  }
  useEffect(()=>{let active=true;humanReviewCapabilities(token).then(r=>{if(active)setStatus(r.status);}).catch(e=>{if(active){setStatus('unavailable');fail(e);}});return()=>{active=false;};},[token]);
  useEffect(()=>{
    if(status!=='ready')return;let active=true;setBusy(true);setError('');setMetrics(undefined);setItems([]);setOffset(null);
    Promise.all([listHumanReviews(token,0,scope),selected?humanReviewMetrics(token,selected.id):Promise.resolve(undefined)]).then(([q,m])=>{if(active){setItems(q.items);setOffset(q.next_offset);setMetrics(m);}}).catch(e=>{if(active)fail(e);}).finally(()=>{if(active)setBusy(false);});
    return()=>{active=false;};
  },[status,token,scope,selected?.id,selected?.version]);
  const run=async(fn:()=>Promise<void>)=>{setBusy(true);setError('');setNotice('');try{await fn();}catch(e){fail(e);}finally{setBusy(false);}};
  const safeUrl=(value:string|null)=>{try{const u=new URL(value||'');return ['http:','https:'].includes(u.protocol)&&!u.username&&!u.password?u.href:null;}catch{return null;}};
  const canJudge=detail?.snapshot&&detail.case_state!=='closed'&&!detail.own_judgment&&((['reviewer_a','reviewer_b'].includes(detail.role)&&detail.state==='waiting_first_pass')||(detail.role==='adjudicator'&&detail.state==='needs_adjudication'));
  return <section className="ox-card p-5 space-y-4">
    <div className="flex items-center gap-2"><ClipboardCheck className="text-blue-700" size={20}/><h2 className="font-semibold text-lg">Human evidence review</h2></div>
    <p className="text-sm text-slate-600">Private, account-separated first passes and third-person adjudication, independent of automated analysis.</p>
    {status==='migration_required'&&<p className="bg-amber-50 text-amber-900 rounded-lg p-3 text-sm">The operator must run <code>python backend/scripts/manage_cases.py migrate-reviews</code>. Existing cases remain available.</p>}
    {status==='loading'&&<p className="text-sm text-slate-500">Checking review capability…</p>}
    {error&&<p role="alert" className="bg-red-50 text-red-800 rounded-lg p-3 text-sm">{error}</p>}
    {notice&&<p role="status" className="bg-emerald-50 text-emerald-800 rounded-lg p-3 text-sm">{notice}</p>}
    {status==='ready'&&<>
      {selected&&<><AssignmentForm key={selected.id+':'+selected.version} selected={selected} busy={busy} onAssign={input=>void run(async()=>{const r=await createHumanReview(token,input);setDetail(r);await refresh();setNotice('Assignment created. Reviewers can sign in to their personal queues.');})}/>
        {metrics&&<div className="rounded-xl border p-3 space-y-2">
          <h3 className="font-medium text-sm">Selected case review metrics</h3>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2">{[['Assignments',metrics.tasks],['Paired first passes',metrics.paired],['Retained',metrics.retained],['Relation agreement',metrics.relation_agreement===null?'—':(100*metrics.relation_agreement).toFixed(1)+'%']].map(([l,n])=><div key={l} className="rounded bg-slate-50 p-2"><p className="text-xs text-slate-500">{l}</p><p className="font-semibold">{n}</p></div>)}</div>
          <p className="text-xs text-slate-600">Cohen’s kappa: {metrics.cohen_kappa?.toFixed(3)??'undefined'} · {Object.entries(metrics.states).map(([k,v])=>human(k)+': '+v).join(' · ')||'No assignments'}</p>
          <p className="text-xs text-slate-600">Retained candidate rule comparison: {metrics.rule_comparison.correct_directional} matching directional, {metrics.rule_comparison.wrong_directional} disagreeing directional, {metrics.rule_comparison.abstained} abstentions. Not verified fact-check accuracy.</p>
          <p className="text-xs text-slate-600">Candidate errors: {metrics.rule_comparison.missed_directional} missed directional labels · {metrics.rule_comparison.directional_on_neutral} directional on human neutral · {metrics.rule_comparison.opposite_directional} opposite direction.</p>
          {!!metrics.rule_comparison.matrix.length&&<details><summary className="cursor-pointer text-xs font-medium">Human vs rule comparison matrix</summary><div className="overflow-x-auto"><table className="w-full text-xs mt-2 text-left"><thead><tr className="border-b"><th>Human relation</th><th>Rule candidate</th><th>Count</th></tr></thead><tbody>{metrics.rule_comparison.matrix.map(r=><tr className="border-b" key={r.human_relation+r.rule_candidate}><td className="py-1">{human(r.human_relation)}</td><td>{human(r.rule_candidate)}</td><td>{r.count}</td></tr>)}</tbody></table></div></details>}
          <details><summary className="cursor-pointer text-xs font-medium">Dimension agreement and limitations</summary><ul className="text-xs list-disc pl-5 mt-2 space-y-1">{dims.map(k=><li key={k}>{k}: {metrics.dimension_agreement[k+'_agreement']||0}/{metrics.dimension_agreement[k+'_paired']||0} paired agreements</li>)}{metrics.limitations.map(l=><li key={l}>{l}</li>)}</ul></details>
          <button disabled={busy||!metrics.export_ready} className={btn} onClick={()=>void run(async()=>{const result=await exportHumanReviews(token,selected.id);const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='originx-private-reviewed-candidates.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);setNotice('Private candidate export prepared. Do not commit source texts or judgments.');})}><Download size={16}/> Export resolved private candidates</button>
          <p className="text-xs text-slate-500">Export requires all active assignments resolved and at least one retained candidate. Not a promoted dataset.</p>
        </div>}
      </>}
      <div className="flex flex-wrap gap-2 justify-between items-center"><h3 className="font-semibold text-sm">Your review queue</h3><div className="flex items-center gap-2">{selected&&<label className="text-xs flex gap-1 items-center"><input type="checkbox" checked={caseOnly} disabled={busy} onChange={e=>setCaseOnly(e.target.checked)}/> Selected case only</label>}<button className={btn} disabled={busy} onClick={()=>void run(async()=>{await refresh();if(detail)setDetail(await readHumanReview(token,detail.id));})}><RefreshCw size={15}/> Refresh</button></div></div>
      {!items.length&&<p className="text-sm text-slate-500">No assigned reviews in this view.</p>}
      <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-2">{items.map(r=><button key={r.id} disabled={busy} className={`text-left rounded-lg border p-3 text-xs space-y-1 ${detail?.id===r.id?'border-blue-500 bg-blue-50':''}`} onClick={()=>void run(async()=>setDetail(await readHumanReview(token,r.id)))}><p className="font-semibold">{roles[r.role]} · {r.id.slice(0,8)}</p><p>{human(r.state)} · {r.submitted_count}/2 first passes</p><p className="text-slate-500">Expires {new Date(r.expires_at*1000).toLocaleDateString()}</p></button>)}</div>
      {offset!==null&&<button disabled={busy} className={btn} onClick={()=>void run(async()=>refresh(offset))}>Load more assignments</button>}
      {detail&&<div className="rounded-xl border p-4 space-y-3">
        <div className="flex justify-between gap-2 items-start"><div><h3 className="font-semibold text-sm">{roles[detail.role]} · {detail.id.slice(0,8)}</h3><p className="text-xs text-slate-500">{human(detail.state)} · {detail.submitted_count}/2 first passes · {human(detail.case_state)}</p></div><button disabled={busy} className={btn} onClick={()=>setDetail(undefined)}>Close details</button></div>
        {detail.assignments&&<p className="text-xs text-slate-600">{Object.entries(detail.assignments).map(([r,n])=>human(r)+': '+n).join(' · ')}</p>}
        {detail.snapshot?<><p className="text-xs text-slate-500">Frozen claim</p><p className="font-medium text-sm break-words">{detail.snapshot.claim}</p><p className="text-xs text-slate-500">Exact source excerpt · Unicode [{detail.snapshot.start}, {detail.snapshot.end}) · language {detail.snapshot.language}</p><blockquote className="rounded-lg bg-slate-50 p-3 whitespace-pre-wrap break-words text-sm">{detail.snapshot.passage}</blockquote>
          <p className="text-xs break-words">{detail.snapshot.source.title||'Untitled source'} · {detail.snapshot.source.publisher||'Publisher not supplied'} · {detail.snapshot.source.published_at||'Date not supplied'}</p>
          {safeUrl(detail.snapshot.source.url)&&<a href={safeUrl(detail.snapshot.source.url)!} target="_blank" rel="noopener noreferrer" className="text-xs text-blue-700 underline break-all">Open unverified original source</a>}
          <p className="text-xs text-slate-500 break-all">Snapshot SHA-256: {detail.snapshot_sha256}</p>
        </>:<p className="text-sm text-slate-600">Adjudicator access to the source and judgments opens only for a disagreement after both first passes lock.</p>}
        {!!detail.first_pass.length&&<div className="space-y-2"><h4 className="font-medium text-sm">Locked judgments</h4>{detail.first_pass.map(j=><div key={j.role} className="border rounded p-2"><p className="text-xs font-semibold">{human(j.role)}</p><JudgmentView j={j.judgment}/></div>)}</div>}
        {detail.own_judgment&&<div className="bg-slate-50 rounded p-3"><p className="font-semibold text-xs">Your locked judgment</p><JudgmentView j={detail.own_judgment}/></div>}
        {detail.final&&<div className="bg-emerald-50 rounded p-3"><p className="text-xs font-semibold">Retained human candidate · not verified truth</p><JudgmentView j={detail.final}/></div>}
        {canJudge&&<ReviewForm key={detail.id+detail.state} detail={detail} busy={busy} onSubmit={j=>void run(async()=>{const updated=await submitHumanReview(token,detail.id,detail.snapshot_sha256!,j,detail.role==='adjudicator');setDetail(updated);await refresh();setNotice('Judgment locked.');})}/>}
        {detail.role==='owner'&&<button disabled={busy} className={btn+' text-red-700'} onClick={()=>{if(window.confirm('Revoke this assignment and permanently delete all associated judgments from the active database? Exports cannot be recalled.'))void run(async()=>{await deleteHumanReview(token,detail.id);setDetail(undefined);await refresh();setNotice('Assignment and judgments deleted.');});}}><Trash2 size={16}/> Revoke assignment</button>}
      </div>}
    </>}
  </section>;
}
