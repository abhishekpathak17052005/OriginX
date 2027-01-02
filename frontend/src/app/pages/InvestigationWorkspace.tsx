import { useEffect, useState } from 'react';
import { Archive, CalendarClock, FileText, FolderOpen, LockKeyhole, LogOut, Plus, RefreshCw, Search, ShieldCheck, Trash2, Download } from 'lucide-react';
import { Sidebar } from '../components/Sidebar';
import { ProvenancePanel } from '../components/ProvenancePanel';
import { HumanReviewPanel } from '../components/HumanReviewPanel';
import { ApiError, caseCapabilities, caseLogin, caseLogout, listCases, createCase, readCase, changeCase, addCaseDocument, deleteCaseDocument, analyzeCase, deleteCase, type CaseSession, type CaseSummary, type CaseDetail, type CaseState, type ProvenanceInput } from '../services/api';

const field = 'w-full rounded-lg border bg-slate-50 p-2.5 text-sm';
const btn = 'rounded-lg border px-3 py-2 text-sm font-medium inline-flex items-center gap-2 disabled:opacity-50';
const time = (seconds: number) => new Date(seconds * 1000).toLocaleString();
const labels: Record<CaseState, string> = { open: 'Open', in_review: 'In review', closed: 'Closed' };
const emptyDoc = (): ProvenanceInput => ({ title: '', body: '', publisher: '', url: '', published_at: '', role: 'unknown', links: [] });
// Memory only. A full refresh closes the browser-side session; tokens never enter localStorage.
let memorySession: CaseSession | undefined;

export function InvestigationWorkspace() {
  const [session, setSession] = useState<CaseSession | undefined>(() => memorySession && memorySession.expires_at > Date.now()/1000 ? memorySession : undefined);
  const [cap, setCap] = useState('loading');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [rows, setRows] = useState<CaseSummary[]>([]);
  const [selected, setSelected] = useState<CaseDetail>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [search, setSearch] = useState('');
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState('');
  const [claim, setClaim] = useState('');
  const [retention, setRetention] = useState<7|30|90>(30);
  const [accepted, setAccepted] = useState(false);
  const [editTitle, setEditTitle] = useState('');
  const [notes, setNotes] = useState('');
  const [state, setState] = useState<CaseState>('open');
  const [document, setDocument] = useState<ProvenanceInput>(emptyDoc);
  const [refs, setRefs] = useState('');
  const [docAccepted, setDocAccepted] = useState(false);
  const [adding, setAdding] = useState(false);

  const clear = () => { memorySession=undefined; setSession(undefined); setRows([]); setSelected(undefined); setPassword(''); setUsername('');setTitle('');setClaim('');setAccepted(false);setCreating(false);setEditTitle('');setNotes('');setDocument(emptyDoc());setRefs('');setDocAccepted(false);setAdding(false);setSearch('');setNotice(''); };
  const handleError = (e: unknown) => {
    if (e instanceof ApiError && e.status===401) clear();
    setError(e instanceof Error ? e.message : 'Request failed.');
  };
  const run = async (fn: ()=>Promise<void>) => {
    setBusy(true); setError(''); setNotice('');
    try { await fn(); } catch (e) { handleError(e); } finally {setBusy(false);}
  };
  const load = async (token: string) => { const result=await listCases(token); if (memorySession?.access_token===token) setRows(result.cases); };
  function select(d: CaseDetail) {
    if (!memorySession || memorySession.expires_at <= Date.now()/1000) return;
    setSelected(d);setEditTitle(d.title);setNotes(d.notes);setState(d.state);setAdding(false);setDocument(emptyDoc());setDocAccepted(false);setRefs('');
    const {notes: _notes, documents: _docs, audit: _audit, report: _report, ...summary}=d;
    setRows(old=>[summary,...old.filter(r=>r.id!==d.id)]);
  }
  async function open(id:string) {
    if (!session) return;
    await run(async()=>{select(await readCase(session.access_token,id));setCreating(false);});
  }
  useEffect(()=>{
    let active=true;
    caseCapabilities().then(value=>{if(active)setCap(value.status);}).catch(()=>{if(active)setCap('unavailable');});
    return ()=>{active=false;};
  },[]);
  useEffect(()=>{
    if (!session) return;
    let active=true;
    setBusy(true);
    listCases(session.access_token).then(data=>{if(active)setRows(data.cases);}).catch(e=>{if(active)handleError(e);}).finally(()=>{if(active)setBusy(false);});
    return ()=>{active=false;};
  },[session]);
  // Clear browser-held private content at expiration, even when idle.
  useEffect(()=>{
    if (!session) return;
    const id=window.setTimeout(()=>{clear();setError('Session expired. Sign in again.');}, Math.max(0,session.expires_at*1000-Date.now()));
    return ()=>window.clearTimeout(id);
  },[session]);

  const signIn = () => run(async()=>{const result=await caseLogin(username,password);memorySession=result;setPassword('');setSession(result);});
  const signOut = () => run(async()=>{if(session)await caseLogout(session.access_token);clear();setNotice('Signed out.');});
  const authorizedSession = session?.access_token;
  const canEdit = !!selected && selected.state!=='closed';
  const update = (action:(token:string,d:CaseDetail)=>Promise<CaseDetail>, message:string) => {
    if (!authorizedSession || !selected) return;
    void run(async()=>{select(await action(authorizedSession,selected));setNotice(message);});
  };
  const exportCase = () => {
    if (!selected) return;
    const url=URL.createObjectURL(new Blob([JSON.stringify({format:'originx-private-case-v1',exported_at:new Date().toISOString(),case:selected},null,2)],{type:'application/json'}));
    const a=window.document.createElement('a');a.href=url;a.download='originx-investigation-'+selected.id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
  const example = () => {
    if (!selected) return;
    const first=selected.document_count===0;
    setDocument({...emptyDoc(),title:first?'Fictional transit notice':'Fictional changed-duration bulletin',publisher:first?'Fictional transit authority':'Fictional community bulletin',url:first?'https://metro.example.invalid/notice':'https://bulletin.example.invalid/story',published_at:first?'2026-06-12T02:30:00Z':'2026-06-12',role:first?'primary':'secondary',body:first?'Metro service will be suspended for 2 hours tomorrow for maintenance.':'Metro service will be suspended for 24 hours tomorrow for maintenance.'});
    setRefs(first?'':'https://metro.example.invalid/notice');setDocAccepted(false);
  };
  const shown=rows.filter(r=>`${r.title} ${r.claim} ${labels[r.state]}`.toLowerCase().includes(search.toLowerCase()));
  const refList=refs.split('\n').map(x=>x.trim()).filter(Boolean);
  return <div className="min-h-screen bg-slate-50 text-slate-900"><Sidebar/><main className="ml-64 max-w-[1540px] space-y-5">
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div><div className="flex items-center gap-2 text-blue-700 text-sm font-medium"><FolderOpen size={18}/> Private investigations</div><h1 className="text-3xl font-bold mt-3">Investigation workspace</h1><p className="text-slate-600 max-w-2xl mt-2">Collect authorized documents, inspect source relationships, save review notes and reopen retained cases.</p></div>
      {session&&<div className="flex items-center gap-2 text-sm"><span className="flex items-center gap-1"><ShieldCheck size={18} className="text-emerald-700"/>{session.username}</span><button disabled={busy} className={btn} onClick={()=>void signOut()}><LogOut size={16}/> Sign out</button></div>}
    </header>
    {error&&<p role="alert" className="text-sm rounded-lg bg-red-50 text-red-800 p-3">{error}</p>}
    {error&&session&&<button className={btn} disabled={busy} onClick={()=>{clear();setError("Browser session cleared only. Server token may remain valid until expiry.");}}>Clear local session</button>}
    {notice&&<p role="status" className="rounded-lg bg-emerald-50 text-emerald-800 p-3 text-sm">{notice}</p>}
    {!session?<section className="ox-card p-6 max-w-lg space-y-4"><LockKeyhole className="text-blue-700" size={26}/><h2 className="font-semibold text-lg">Analyst sign-in</h2>
      {cap==='disabled'?<div className="rounded-lg bg-amber-50 p-4 text-sm text-amber-900">Private storage is not enabled on this server. The operator must initialize the case database and provision an analyst account. Public analysis tools remain available.</div>:cap==='loading'?<p role="status" className="text-sm">Checking workspace availability…</p>:<form className="space-y-3" onSubmit={e=>{e.preventDefault();void signIn();}}>
        {cap==='unavailable'&&<p className="text-sm text-amber-800">Could not check configuration. Verify the backend is running.</p>}
        <label className="block text-sm space-y-1">Analyst name<input className={field} autoComplete="username" maxLength={48} value={username} onChange={e=>setUsername(e.target.value)} required disabled={busy}/></label>
        <label className="block text-sm space-y-1">Password<input className={field} type="password" autoComplete="current-password" maxLength={256} value={password} onChange={e=>setPassword(e.target.value)} required disabled={busy}/></label>
        <button className="primary-button" disabled={busy||!username||!password}>{busy?'Signing in…':'Sign in'}</button>
      </form>}
      <p className="text-xs text-slate-500">Accounts are created by the operator. Sign-in tokens remain in browser memory; a refresh requires signing in again.</p>
    </section>:<>
    <HumanReviewPanel key={selected?.id||"queue"} token={session.access_token} selected={selected} onUnauthorized={()=>{clear();setError('Session expired. Sign in again.');}}/>
    <div className="grid sm:grid-cols-3 gap-3">
      {[[rows.length,'Saved cases',FolderOpen],[rows.filter(r=>r.state!=='closed').length,'Active cases',FileText],[rows.filter(r=>r.state==='closed').length,'Closed cases',Archive]].map(([value,label,Icon])=>{const MetricIcon=Icon as typeof FolderOpen;return <div key={String(label)} className="ox-card p-4 flex justify-between items-center"><div><p className="text-sm text-slate-500">{String(label)}</p><strong className="text-2xl">{String(value)}</strong></div><MetricIcon className="text-blue-700" size={22}/></div>;})}
    </div>
    <div className="grid xl:grid-cols-[300px_minmax(0,1fr)] gap-4 items-start">
      <section className="ox-card p-4 space-y-3">
        <div className="flex justify-between items-center gap-2"><h2 className="font-semibold">Your cases</h2><button disabled={busy} className={btn} aria-label="Refresh cases" onClick={()=>void run(async()=>{await load(session.access_token);if(selected)select(await readCase(session.access_token,selected.id));})}><RefreshCw size={16}/></button></div>
        <button disabled={busy||rows.length>=10} className="primary-button w-full" onClick={()=>{setCreating(true);setSelected(undefined);setTitle('');setClaim('');setAccepted(false);}}><Plus size={16}/> New investigation</button>
        <label className="flex items-center gap-2 border rounded-lg px-2"><Search size={16}/><input aria-label="Search your cases" className="w-full py-2 text-sm bg-transparent" placeholder="Search cases" value={search} onChange={e=>setSearch(e.target.value)}/></label>
        {!shown.length&&<p className="text-xs text-slate-500">{rows.length?'No matching cases.':'No saved investigations yet.'}</p>}
        {shown.map(row=><button disabled={busy} key={row.id} onClick={()=>void open(row.id)} className={`block w-full border rounded-xl text-left p-3 space-y-1 ${selected?.id===row.id?'border-blue-500 bg-blue-50':'bg-white'}`}><p className="text-sm font-medium break-words">{row.title}</p><p className="text-xs text-slate-500">{labels[row.state]} · {row.document_count} documents</p><p className="text-xs text-slate-500">Expires {new Date(row.expires_at*1000).toLocaleDateString()}</p></button>)}
        <p className="text-xs text-slate-500">{rows.length}/10 retained cases</p>
      </section>
      <div className="space-y-4">
        {creating&&<form className="ox-card p-5 space-y-4" onSubmit={e=>{e.preventDefault();if(!accepted)return;void run(async()=>{const result=await createCase(session.access_token,{title,claim,retention_days:retention,authorized:true});select(result);setCreating(false);setNotice('Investigation created.');});}}>
          <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="font-semibold text-lg">New investigation</h2><button type="button" disabled={busy} className={btn} onClick={()=>{setTitle('Fictional metro maintenance case');setClaim('Metro service will be suspended for 24 hours tomorrow for maintenance.');setAccepted(false);}}>Fill fictional example</button></div>
          <label className="block text-sm space-y-1">Case title<input className={field} value={title} onChange={e=>setTitle(e.target.value)} maxLength={150} required disabled={busy}/></label>
          <label className="block text-sm space-y-1">Claim under investigation (fixed for this case)<textarea className={field} rows={3} maxLength={2000} value={claim} onChange={e=>setClaim(e.target.value)} required disabled={busy}/></label>
          <label className="block text-sm space-y-1">Retention period<select className={field} value={retention} onChange={e=>setRetention(Number(e.target.value) as 7|30|90)} disabled={busy}><option value={7}>7 days</option><option value={30}>30 days</option><option value={90}>90 days</option></select></label>
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={accepted} disabled={busy} onChange={e=>setAccepted(e.target.checked)}/><span>I am authorized to store this investigation. The claim and saved evidence will be retained on the case server until expiry or deletion. Avoid private or sensitive material.</span></label>
          <div className="flex gap-2"><button disabled={busy||!accepted||!claim.trim()||!title.trim()} className="primary-button">Create case</button><button type="button" disabled={busy} className={btn} onClick={()=>setCreating(false)}>Cancel</button></div>
        </form>}
        {!creating&&!selected&&<div className="ox-card p-7"><FolderOpen className="text-blue-700" size={28}/><h2 className="font-semibold text-lg mt-3">Select or create an investigation</h2><p className="text-sm text-slate-500 mt-2">Cases are private to your analyst account. Public analyses are not saved automatically.</p></div>}
        {selected&&<>
          <section className="ox-card p-5 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-2"><div className="min-w-0"><p className="text-xs font-medium text-blue-700">{labels[selected.state]} · Version {selected.version}</p><h2 className="text-xl font-semibold break-words mt-1">{selected.title}</h2></div><button disabled={busy} className={btn} onClick={exportCase}><Download size={16}/> Export full case</button></div>
            <p className="text-slate-700 break-words">{selected.claim}</p><p className="flex gap-2 text-xs text-slate-500 items-center"><CalendarClock size={16}/> Expires {time(selected.expires_at)} · Export contains full saved document text.</p>
            <form className="space-y-3" onSubmit={e=>{e.preventDefault();update((token,d)=>changeCase(token,d.id,{title:editTitle,notes,state,version:d.version}),'Case details saved.');}}>
              <div className="grid sm:grid-cols-2 gap-3"><label className="block text-sm space-y-1">Case title<input className={field} value={editTitle} maxLength={150} onChange={e=>setEditTitle(e.target.value)} disabled={busy}/></label><label className="block text-sm space-y-1">Review status<select className={field} value={state} onChange={e=>setState(e.target.value as CaseState)} disabled={busy}><option value="open">Open</option><option value="in_review">In review</option><option value="closed">Closed</option></select></label></div>
              <label className="block text-sm space-y-1">Analyst notes<textarea className={field} rows={3} maxLength={4000} value={notes} disabled={busy} onChange={e=>setNotes(e.target.value)}/></label>
              <button className={btn} disabled={busy||!editTitle.trim()||(editTitle===selected.title&&notes===selected.notes&&state===selected.state)}>Save details</button>
            </form>
          </section>
          <section className="ox-card p-5 space-y-4">
            <div className="flex flex-wrap justify-between items-center gap-3"><div><h3 className="font-semibold">Evidence collection</h3><p className="text-xs text-slate-500">{selected.document_count}/12 documents · saved text snapshots</p></div><button className={btn} disabled={busy||!canEdit||selected.document_count>=12} onClick={()=>setAdding(!adding)}><Plus size={16}/> Add document</button></div>
            {!canEdit&&<p className="rounded-lg p-3 bg-amber-50 text-amber-900 text-sm">Case closed. Change its status to Open or In review and save to reopen.</p>}
            {selected.documents.map(d=><div key={d.id} className="border rounded-xl p-3 space-y-2"><div className="flex justify-between items-start gap-3"><div className="min-w-0"><p className="font-medium break-words">{d.document.title||'Untitled source'}</p><p className="text-xs text-slate-500 break-words">{d.document.publisher||'Publisher not supplied'} · {d.document.published_at||'Unknown publication date'}</p></div><button className="text-rose-700 disabled:opacity-50" disabled={busy||!canEdit} aria-label="Delete document" onClick={()=>{if(window.confirm('Delete this saved document? The current provenance report will also be removed.'))update((token,c)=>deleteCaseDocument(token,c.id,d.id,c.version),'Document deleted.');}}><Trash2 size={16}/></button></div><p className="text-xs font-mono break-all text-slate-500">SHA-256 {d.body_sha256}</p><details className="text-sm"><summary className="cursor-pointer">View saved text and metadata</summary><p className="whitespace-pre-wrap break-words mt-2">{d.document.body}</p><p className="text-xs break-all text-slate-500 mt-2">{d.document.url||'No source URL'} · declared role {d.document.role}</p>{d.document.links.map((link,i)=><p key={i} className="text-xs break-all text-slate-500">Declared reference: {link}</p>)}</details></div>)}
            {adding&&canEdit&&<form className="border rounded-xl p-4 space-y-3" onSubmit={e=>{e.preventDefault();if(!docAccepted)return;update((token,c)=>addCaseDocument(token,c.id,{...document,links:refList},c.version),'Document saved. Rebuild the source report.');}}>
              <div className="flex flex-wrap justify-between items-center"><h4 className="font-semibold text-sm">Save authorized document</h4><button type="button" disabled={busy} className={btn} onClick={example}>Fill fictional document</button></div>
              <div className="grid sm:grid-cols-2 gap-3">{([{key:'title',label:'Title',max:300},{key:'publisher',label:'Reported publisher',max:150},{key:'url',label:'Public source URL',max:2000},{key:'published_at',label:'Reported ISO date/time',max:100}] as const).map(f=><label className="block text-sm space-y-1" key={f.key}>{f.label}<input className={field} maxLength={f.max} value={document[f.key]??''} onChange={e=>setDocument(old=>({...old,[f.key]:e.target.value}))} disabled={busy}/></label>)}</div>
              <label className="block text-sm space-y-1">Declared role<select className={field} value={document.role} onChange={e=>setDocument(old=>({...old,role:e.target.value as ProvenanceInput['role']}))} disabled={busy}><option value="unknown">Unknown</option><option value="primary">Primary (declared)</option><option value="secondary">Secondary (declared)</option></select></label>
              <label className="block text-sm space-y-1">Document text · {document.body.length}/25,000<textarea className={field} rows={5} maxLength={25000} value={document.body} onChange={e=>setDocument(old=>({...old,body:e.target.value}))} required disabled={busy}/></label>
              <label className="block text-sm space-y-1">Referenced URLs (one per line, maximum 20)<textarea className={field} rows={2} maxLength={42000} value={refs} onChange={e=>setRefs(e.target.value)} disabled={busy}/></label>
              <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={docAccepted} onChange={e=>setDocAccepted(e.target.checked)} disabled={busy}/> I am authorized to retain this exact text. No URL is fetched; metadata is unverified.</label>
              <div className="flex gap-2"><button className="primary-button" disabled={busy||!docAccepted||!document.body.trim()||refList.length>20||refList.some(x=>x.length>2000)}>Save evidence</button><button type="button" className={btn} disabled={busy} onClick={()=>setAdding(false)}>Cancel</button></div>
            </form>}
            <button className="primary-button" disabled={busy||!canEdit||!selected.document_count} onClick={()=>update((token,d)=>analyzeCase(token,d.id,d.version),'Source trail analyzed and saved.')}>{busy?'Working…':selected.report?'Rebuild saved source report':'Analyze and save source report'}</button>
            {!selected.report&&<p className="text-xs text-slate-500">No current report. Document additions or removals invalidate the prior report.</p>}
            {selected.report_at&&<p className="text-xs text-slate-500 break-all">Report generated {time(selected.report_at)} · SHA-256 {selected.report_sha256}</p>}
          </section>
          {selected.report&&<ProvenancePanel report={selected.report}/>}
          <section className="ox-card p-5 space-y-3"><h3 className="font-semibold">Case activity</h3><p className="text-xs text-slate-500">Most recent 200 server-recorded events. Not a signed or immutable custody log.</p>{selected.audit.map(a=><div className="flex flex-wrap justify-between gap-2 text-sm border-b pb-2" key={a.seq}><span>{a.event.replaceAll('_',' ')}</span><span className="text-xs text-slate-500">{time(a.created_at)}</span></div>)}</section>
          <section className="ox-card p-4 space-y-2"><h3 className="font-semibold">Delete investigation</h3><p className="text-xs text-slate-500">Permanently removes the case, documents, review assignments, judgments, report and activity from the active database. Previously exported files and backups are not affected.</p><button disabled={busy} className={btn+' text-rose-700'} onClick={()=>{if(!window.confirm('Permanently delete the entire investigation and its saved evidence?'))return;void run(async()=>{await deleteCase(session.access_token,selected.id,selected.version);setRows(old=>old.filter(r=>r.id!==selected.id));setSelected(undefined);setNotice('Investigation deleted.');});}}><Trash2 size={16}/> Delete case</button></section>
        </>}
      </div>
    </div>
    </>}
  </main></div>;
}
