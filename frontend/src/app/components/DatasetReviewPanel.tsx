import { useState } from 'react';
import { ClipboardCheck, Download, ExternalLink, FileUp } from 'lucide-react';

type Language = 'en' | 'hi' | 'mr';
type Stage = 'review' | 'adjudication';
type Judgment = {
  relation: string; source_fidelity: string; translation_fidelity: string;
  clarity: string; rationale: string; reviewed_date: string; attested: boolean; decision?: string;
};
type Task = {
  task_id: string; language: Language; premise: string; hypothesis: string; source_urls: string[];
  english_reference?: { premise: string; hypothesis: string }; first_pass?: Judgment[];
};
type Packet = {
  format: 'originx-review-v1'; dataset_sha256: string; session_id: string; reviewer_id: string;
  stage: Stage; tasks: Task[]; responses: Record<string, Judgment>;
};
const relations = ['entailment','contradiction','neutral','cannot_determine'];
const quality = ['verified','issue','uncertain'];
const clarity = ['clear','ambiguous','uncertain'];
const labels: Record<Language,string> = {en:'English',hi:'Hindi',mr:'Marathi'};
const display = (value: string) => value.replace(/_/g,' ');
const text = (value: unknown): value is string => typeof value === 'string' && value.length > 0 && value.length <= 2000;
const safeUrl = (value: unknown): value is string => {
  try {
    if (typeof value !== 'string' || value.length > 2048) return false;
    const url = new URL(value);
    return url.protocol === 'https:' && !!url.hostname && !url.username && !url.password;
  } catch { return false; }
};
const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v);
function validJudgment(value: unknown, language: Language, stage: Stage): value is Judgment {
  if (!isObject(value) || !relations.includes(String(value.relation)) || !quality.includes(String(value.source_fidelity))
    || !(language === 'en' ? ['not_applicable'] : quality).includes(String(value.translation_fidelity))
    || !clarity.includes(String(value.clarity)) || typeof value.rationale !== 'string'
    || value.rationale.trim().length < 10 || value.rationale.trim().length > 1000
    || typeof value.reviewed_date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value.reviewed_date)
    || Number.isNaN(Date.parse(value.reviewed_date)) || new Date(value.reviewed_date).toISOString().slice(0,10) !== value.reviewed_date
    || value.attested !== true) return false;
  if (stage === 'review') return value.decision === undefined;
  if (value.decision === 'exclude') return true;
  return value.decision === 'retain' && value.relation !== 'cannot_determine'
    && value.source_fidelity === 'verified' && ['verified','not_applicable'].includes(String(value.translation_fidelity)) && value.clarity === 'clear';
}

function readPacket(value: unknown): Packet {
  if (!isObject(value) || value.format !== 'originx-review-v1'
    || value.dataset_sha256 !== '29bce58d4da606f3388201d28b87c0bed052f83e7cfff1017e478b4e3f97b6ab'
    || typeof value.session_id !== 'string' || !/^[a-f0-9]{32}$/.test(value.session_id)
    || typeof value.reviewer_id !== 'string' || !/^[a-z][a-z0-9_-]{2,31}$/.test(value.reviewer_id)
    || (value.stage !== 'review' && value.stage !== 'adjudication')
    || !Array.isArray(value.tasks) || !value.tasks.length || value.tasks.length > 324
    || !isObject(value.responses)) throw new Error('This is not a supported OriginX v1 reviewer packet.');
  const ids = new Set<string>();
  for (const task of value.tasks) {
    if (!isObject(task) || typeof task.task_id !== 'string' || !/^[a-f0-9]{32}$/.test(task.task_id)
      || ids.has(task.task_id) || !['en','hi','mr'].includes(String(task.language))
      || !text(task.premise) || !text(task.hypothesis) || !Array.isArray(task.source_urls)
      || !task.source_urls.length || task.source_urls.length > 2 || !task.source_urls.every(safeUrl)
      || (task.language !== 'en' && (!isObject(task.english_reference) || !text(task.english_reference.premise) || !text(task.english_reference.hypothesis)))
      || (value.stage === 'adjudication' && (!Array.isArray(task.first_pass) || task.first_pass.length !== 2
        || !task.first_pass.every(r => validJudgment(r,task.language as Language,'review')))))
      throw new Error('Malformed reviewer task. Request a fresh packet from the coordinator.');
    ids.add(task.task_id);
  }
  for (const [id, response] of Object.entries(value.responses)) {
    const task = value.tasks.find(t => t.task_id === id);
    if (!task || !validJudgment(response,task.language,value.stage)) throw new Error('Packet contains an invalid saved judgment.');
  }
  // The offline collector verifies the original assignment and every immutable task.
  return value as unknown as Packet;
}

function today() {
  const now = new Date();
  return [now.getFullYear(),String(now.getMonth()+1).padStart(2,'0'),String(now.getDate()).padStart(2,'0')].join('-');
}

function ReviewForm({task, stage, initial, save}: {task: Task; stage: Stage; initial?: Judgment; save: (r: Judgment) => void}) {
  const [draft,setDraft] = useState<Judgment>(initial ?? {relation:'',source_fidelity:'',translation_fidelity:task.language === 'en' ? 'not_applicable' : '',
    clarity:'',rationale:'',reviewed_date:today(),attested:false,...(stage === 'adjudication' ? {decision:''} : {})});
  const select = (name: keyof Judgment, label: string, options: string[]) => <label className="block space-y-1 text-sm font-medium">
    {label}<select className="block w-full rounded-lg border bg-white p-2 text-sm font-normal" value={String(draft[name] ?? '')}
      onChange={e => setDraft(p => ({...p,[name]:e.target.value}))}>
      <option value="">Choose…</option>{options.map(v => <option key={v} value={v}>{display(v)}</option>)}
    </select>
  </label>;
  return <form className="space-y-3" onSubmit={e => {e.preventDefault(); if (validJudgment(draft,task.language,stage)) save({...draft,rationale:draft.rationale.trim()});}}>
    <div className="grid gap-3 sm:grid-cols-2">
      {select('relation','Evidence supports, conflicts with, or does not establish the claim?',relations)}
      {select('source_fidelity','Does the evidence faithfully summarize the cited source?',quality)}
      {task.language !== 'en' && select('translation_fidelity','Do the localized claim and evidence preserve English meaning?',quality)}
      {select('clarity','Is the claim/evidence relationship clear?',clarity)}
      {stage === 'adjudication' && select('decision','Resolve the flagged row',['retain','exclude'])}
    </div>
    <label className="block space-y-1 text-sm font-medium">Rationale (10–1,000 characters)
      <textarea rows={3} value={draft.rationale} maxLength={1000} onChange={e=>setDraft(p=>({...p,rationale:e.target.value}))}
        className="block w-full rounded-lg border p-3 font-normal" placeholder="Explain your judgment, evidence issues or translation uncertainty. Do not include personal information."/>
    </label>
    <label className="block text-sm font-medium">Review date
      <input type="date" value={draft.reviewed_date} onChange={e=>setDraft(p=>({...p,reviewed_date:e.target.value}))} className="ml-2 rounded-lg border p-2"/>
    </label>
    <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={draft.attested} onChange={e=>setDraft(p=>({...p,attested:e.target.checked}))} className="mt-1"/>
      <span>{stage === 'review' ? 'I made this judgment independently, without the author label or another reviewer’s answers. I checked the cited source or marked its fidelity uncertain.' : 'I made this adjudication independently of the first-pass reviewers and checked the cited source or marked its fidelity uncertain.'}</span>
    </label>
    <button type="submit" className="primary-button" disabled={!validJudgment(draft,task.language,stage)}>Save judgment</button>
  </form>;
}

export function DatasetReviewPanel() {
  const [packet,setPacket] = useState<Packet>();
  const [index,setIndex] = useState(0);
  const [error,setError] = useState('');
  const [notice,setNotice] = useState('');
  const [generation,setGeneration] = useState(0);
  const task = packet?.tasks[index];
  const saved = packet ? Object.keys(packet.responses).length : 0;
  async function importFile(file: File) {
    setError('');setNotice('');
    if (packet && !window.confirm('Open another packet? Export saved judgments first if you want to keep them.')) return;
    try {
      if (file.size > 8 * 1024 * 1024) throw new Error('Packet exceeds 8 MB.');
      const parsed = readPacket(JSON.parse(await file.text()));
      setPacket(parsed);setIndex(Math.max(0,parsed.tasks.findIndex(t => !parsed.responses[t.task_id])));setGeneration(n=>n+1);
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not open packet.'); }
  }
  function exportPacket() {
    if (!packet) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(packet,null,2)+'\n'],{type:'application/json'}));
    const a = document.createElement('a');a.href=url;a.download=`${packet.stage}-${packet.reviewer_id}-responses.json`;a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
    setNotice('Saved judgments exported. Return this file privately to your coordinator.');
  }
  function save(response: Judgment) {
    if (!packet || !task) return;
    setPacket({...packet,responses:{...packet.responses,[task.task_id]:response}});
    setNotice('Judgment saved in this session. Export the packet before closing the page.');
  }
  return <section className="ox-card space-y-4 p-5" aria-labelledby="review-workbench-heading">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 id="review-workbench-heading" className="flex items-center gap-2 font-semibold"><ClipboardCheck size={19} className="text-blue-700"/> Dataset review workbench</h2>
        <p className="mt-1 text-sm text-slate-600">Open your assigned packet, judge each evidence pair, and return the saved responses to your coordinator. Files stay in your browser; nothing is submitted to OriginX servers.</p></div>
      <a href="https://github.com/abhishekpathak17052005/OriginX/blob/main/docs/DATASET_REVIEW.md" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm text-blue-700 underline">Review instructions <ExternalLink size={14}/></a>
    </div>
    <details open={packet ? true : undefined} className="rounded-xl border p-3 space-y-4">
      <summary className="cursor-pointer font-medium">Open reviewer workbench</summary>
      <p className="text-sm text-slate-600">Two first-pass reviewers per pair and a separate adjudicator for disagreements or fidelity flags. The public v1 dataset is not a new blind test; do not consult its author labels.</p>
      <label className="flex flex-wrap items-center gap-2 text-sm font-medium"><FileUp size={17}/> Open your review or adjudication JSON
        <input type="file" accept=".json,application/json" className="max-w-full rounded-lg border p-2 font-normal" onChange={e=>{const file=e.currentTarget.files?.[0];e.currentTarget.value='';if(file)void importFile(file);}}/>
      </label>
      {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
      {packet && task && <>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div><p className="font-medium">{packet.stage === 'review' ? 'First-pass review' : 'Adjudication'} · {packet.reviewer_id}</p>
            <p className="text-sm text-slate-600">{saved}/{packet.tasks.length} judgments saved in this packet</p></div>
          <button onClick={exportPacket} disabled={!saved} className="inline-flex items-center gap-2 rounded-lg border px-3 py-2 text-sm"><Download size={16}/> Export saved responses</button>
        </div>
        <progress max={packet.tasks.length} value={saved} aria-label="Judgments saved" className="w-full"/>
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <button type="button" className="rounded-lg border px-3 py-2" disabled={index===0} onClick={()=>{setIndex(i=>i-1);setNotice('');}}>Previous</button>
          <span>{index+1}/{packet.tasks.length} · {labels[task.language]} · {packet.responses[task.task_id] ? 'Saved' : 'Not saved'}</span>
          <button type="button" className="rounded-lg border px-3 py-2" disabled={index===packet.tasks.length-1} onClick={()=>{setIndex(i=>i+1);setNotice('');}}>Next</button>
        </div>
        <p className="text-xs text-slate-500">Only saved judgments are exported. Save before navigating or closing the page.</p>
        <div className="space-y-3 rounded-xl border bg-slate-50 p-4">
          <div><p className="text-xs font-medium uppercase text-slate-500">Claim</p><p lang={task.language} className="mt-1 break-words font-medium">{task.hypothesis}</p></div>
          <div><p className="text-xs font-medium uppercase text-slate-500">Evidence summary</p><p lang={task.language} className="mt-1 break-words">{task.premise}</p></div>
          <div className="flex flex-wrap gap-2">{task.source_urls.map((url,i)=><a key={url} href={url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm text-blue-700 underline">Source {i+1} <ExternalLink size={14}/></a>)}</div>
          {task.english_reference && <details className="space-y-2 rounded-lg border bg-white p-3"><summary className="cursor-pointer text-sm font-medium">English reference for translation review</summary><p className="text-sm"><strong>Claim:</strong> {task.english_reference.hypothesis}</p><p className="text-sm"><strong>Evidence:</strong> {task.english_reference.premise}</p></details>}
        </div>
        {task.first_pass && <div className="grid gap-2 sm:grid-cols-2">{task.first_pass.map((r,i)=><div key={i} className="rounded-lg border p-3 text-sm">
          <p className="font-medium">First-pass judgment {i+1}: {display(r.relation)}</p>
          <p className="text-xs text-slate-500">Source: {r.source_fidelity} · Translation: {r.translation_fidelity} · Clarity: {r.clarity}</p><p className="mt-2 break-words">{r.rationale}</p>
        </div>)}</div>}
        <ReviewForm key={`${generation}-${task.task_id}`} task={task} stage={packet.stage} initial={packet.responses[task.task_id]} save={save}/>
      </>}
      {notice && <p role="status" className="rounded-lg bg-blue-50 p-3 text-sm text-blue-800">{notice}</p>}
    </details>
  </section>;
}
