import { useEffect, useState } from 'react';
import { FlaskConical, Route, FileText, Globe2, Plus, Trash2 } from 'lucide-react';
import { Sidebar } from '../components/Sidebar';
import { ProvenancePanel } from '../components/ProvenancePanel';
import { analyzeSourceProvenance, getApprovedProvenanceSources, type ProvenanceReport, type ProvenanceMode, type ProvenanceInput } from '../services/api';

type Draft = ProvenanceInput & { key: number; referenceText: string };
const draft = (key: number): Draft => ({key, title:'', publisher:'', url:'', published_at:'', body:'', role:'unknown', links:[], referenceText:''});
const inputClass = 'w-full rounded-lg border bg-slate-50 p-2.5 text-sm';
const modes = [{id:'synthetic',label:'Fictional case',icon:FlaskConical},{id:'submitted',label:'Submitted documents',icon:FileText},{id:'approved_fetch',label:'Approved retrieval',icon:Globe2}] as const;

export function SourceProvenanceLab() {
  const [mode,setMode] = useState<ProvenanceMode>('synthetic');
  const [claim,setClaim] = useState('');
  const [docs,setDocs] = useState<Draft[]>([draft(1)]);
  const [nextKey,setNextKey] = useState(2);
  const [authorized,setAuthorized] = useState(false);
  const [sources,setSources] = useState<{id:string;url:string}[]>([]);
  const [sourceStatus,setSourceStatus] = useState('not_requested');
  const [sourceIds,setSourceIds] = useState<string[]>([]);
  const [report,setReport] = useState<ProvenanceReport>();
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const reset = () => {setReport(undefined);setError('');};
  useEffect(() => {
    if (mode !== 'approved_fetch') return;
    let active = true;
    setSourceStatus('loading'); setSources([]); setSourceIds([]);
    getApprovedProvenanceSources().then(r => { if(active){setSources(r.sources);setSourceStatus(r.status);} }).catch(() => { if(active) setSourceStatus('unavailable'); });
    return () => {active=false;};
  },[mode]);
  const patch = (key:number, field:Partial<Draft>) => {setDocs(old => old.map(d => d.key===key?{...d,...field}:d));reset();};
  const valid = mode === 'synthetic' || !!claim.trim() && authorized && (mode === 'submitted' ? docs.every(d=>d.body.trim() && d.referenceText.split('\n').filter(x=>x.trim()).length<=20 && d.referenceText.split('\n').every(x=>x.length<=2000)) : sourceIds.length>0);
  async function run() {
    setBusy(true);reset();
    try {
      const documents=docs.map(({key,referenceText,...d})=>({...d,links:referenceText.split('\n').map(x=>x.trim()).filter(Boolean)}));
      setReport(await analyzeSourceProvenance(mode==='synthetic'?{mode}:mode==='submitted'?{mode,claim,authorized,documents}:{mode,claim,authorized,source_ids:sourceIds}));
    }catch(e){setError(e instanceof Error?e.message:'Source trail unavailable.');}finally{setBusy(false);}
  }
  return <div className="min-h-screen bg-slate-50 text-slate-900"><Sidebar/><main className="ml-64 max-w-[1540px] space-y-6">
    <header><div className="flex gap-2 items-center text-blue-700 text-sm font-medium"><Route size={18}/> Source provenance</div><h1 className="text-3xl font-bold mt-3">Follow the source trail.</h1><p className="max-w-3xl text-slate-600 mt-2">Compare document snapshots, trace explicit references and inspect publication-date uncertainty. No automatically verified origin or source independence.</p></header>
    <section className="ox-card p-5 space-y-4">
      <div className="grid sm:grid-cols-3 gap-2">{modes.map(m=><button key={m.id} disabled={busy} aria-pressed={mode===m.id} className={`border rounded-xl p-3 flex items-center gap-2 text-sm font-medium ${mode===m.id?'bg-blue-50 border-blue-500 text-blue-800':'bg-white text-slate-600'}`} onClick={()=>{setMode(m.id);setAuthorized(false);reset();}}><m.icon size={18}/>{m.label}</button>)}</div>
      {mode==='synthetic'?<p className="text-sm text-slate-600">A fictional transit notice, a matching reprint, a changed-duration story and an undated observation. No network or database required.</p>:<>
        <label className="block font-medium text-sm" htmlFor="source-claim">Investigated claim</label><textarea id="source-claim" rows={2} maxLength={2000} disabled={busy} value={claim} onChange={e=>{setClaim(e.target.value);reset();}} className={inputClass}/>
        {mode==='submitted'?<div className="space-y-4">
          <p className="text-xs text-slate-500">Paste documents you are authorized to analyze. URLs and metadata are recorded but not fetched or verified.</p>
          {docs.map((d,i)=><fieldset key={d.key} disabled={busy} className="border rounded-xl p-4 space-y-3"><legend className="text-sm font-semibold px-2">Document {i+1}</legend><div className="flex justify-end">{docs.length>1&&<button className="text-rose-700 flex items-center gap-1 text-xs" onClick={()=>{setDocs(old=>old.filter(x=>x.key!==d.key));reset();}}><Trash2 size={14}/> Remove</button>}</div>
            <div className="grid sm:grid-cols-2 gap-3">
              {([{key:'title',label:'Title',max:300},{key:'publisher',label:'Reported publisher',max:150},{key:'url',label:'Source URL (optional)',max:2000},{key:'published_at',label:'Reported publication date (ISO)',max:100}] as const).map(f=><label key={f.key} className="text-sm space-y-1 block"><span>{f.label}</span><input className={inputClass} maxLength={f.max} value={d[f.key]??''} onChange={e=>patch(d.key,{[f.key]:e.target.value})} placeholder={f.key==='published_at'?'2026-06-12 or 2026-06-12T08:00:00Z':undefined}/></label>)}
              <label className="text-sm space-y-1 block"><span>Declared source role</span><select className={inputClass} value={d.role} onChange={e=>patch(d.key,{role:e.target.value as Draft['role']})}><option value="unknown">Unknown</option><option value="primary">Primary (declared)</option><option value="secondary">Secondary (declared)</option></select></label>
            </div>
            <label className="text-sm space-y-1 block"><span>Document text · {d.body.length.toLocaleString()}/25,000</span><textarea rows={5} className={inputClass} maxLength={25000} value={d.body} onChange={e=>patch(d.key,{body:e.target.value})}/></label>
            <label className="text-sm space-y-1 block"><span>Declared reference URLs (one per line, max 20)</span><textarea rows={2} className={inputClass} maxLength={42000} value={d.referenceText} onChange={e=>patch(d.key,{referenceText:e.target.value})}/></label>
          </fieldset>)}
          <button disabled={busy||docs.length>=12} onClick={()=>{setDocs(old=>[...old,draft(nextKey)]);setNextKey(nextKey+1);reset();}} className="rounded-lg border px-3 py-2 text-sm flex items-center gap-2"><Plus size={16}/> Add document ({docs.length}/12)</button>
        </div>:<div className="space-y-2"><p className="text-xs text-slate-600">Only server-configured exact HTTPS URLs can be retrieved. Select at most three. Configuration presence is not connectivity or permission verification.</p>{sourceStatus==='loading'?<p>Loading approved source list…</p>:sources.length===0?<p className="text-sm text-amber-800">No accessible approved source list ({sourceStatus.replaceAll('_',' ')}). Use submitted documents or ask the operator to configure approved URLs.</p>:sources.map(s=><label key={s.id} className="flex gap-3 items-start border rounded-lg p-3 text-sm"><input type="checkbox" disabled={busy||(!sourceIds.includes(s.id)&&sourceIds.length>=3)} checked={sourceIds.includes(s.id)} onChange={e=>{setSourceIds(old=>e.target.checked?[...old,s.id]:old.filter(x=>x!==s.id));reset();}}/><span className="min-w-0"><strong>{s.id}</strong><span className="block break-all text-xs text-slate-500">{s.url}</span></span></label>)}</div>}
        <label className="flex gap-2 items-start text-sm"><input type="checkbox" disabled={busy} checked={authorized} onChange={e=>{setAuthorized(e.target.checked);reset();}}/><span>I am authorized to analyze these documents or retrieve these approved public sources. Avoid private or sensitive material.</span></label>
      </>}
      <button disabled={busy||!valid} className="primary-button" onClick={()=>void run()}>{busy?'Building source trail…':'Build source trail'}</button>
      {error&&<p role="alert" className="text-sm text-red-800 rounded-lg bg-red-50 p-3">{error}</p>}
      {busy&&<p role="status" className="text-sm text-slate-600">Analyzing bounded snapshots and references.</p>}
    </section>
    {report&&<ProvenancePanel report={report}/>}
  </main></div>;
}
