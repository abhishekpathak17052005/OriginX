import { useState } from 'react';
import { BookOpen, Plus, Trash2 } from 'lucide-react';
import { ReasoningResult } from './ReasoningResult';
import { runEvidenceContext, type EvidenceContextRecord, type EvidenceContextReport, type InvestigationAgentReport } from '../services/api';
import benchmark from '../data/evidenceContextReport.json';

type Span = {start: number; end: number; text: string};
function Highlight({text, spans}: {text: string; spans: Span[]}) {
  // Server offsets are Unicode code points, not UTF-16 code units.
  const chars = Array.from(text);
  let cursor = 0;
  return <span className="whitespace-pre-wrap break-words">{spans.map(s => {
    const prefix = chars.slice(cursor, s.start).join('');
    cursor = s.end;
    return <span key={s.start}>{prefix}<mark className="rounded bg-amber-100 text-slate-900" title={`Characters ${s.start}–${s.end} (end exclusive)`}>{s.text}</mark></span>;
  })}{chars.slice(cursor).join('')}</span>;
}

const empty = (): EvidenceContextRecord => ({passage: '', question: ''});
const status = {answer_and_question: 'Answer + question match', answer_only: 'Answer match', question_only: 'Question only — answer gap', no_lexical_match: 'No lexical match'};
const percent = (n: number, total: number) => (100*n/total).toFixed(1)+'%';

export function EvidenceContextPanel({investigation}: {investigation?: InvestigationAgentReport}) {
  const [claim, setClaim] = useState('');
  const [records, setRecords] = useState<EvidenceContextRecord[]>([empty()]);
  const [result, setResult] = useState<EvidenceContextReport>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [sample, setSample] = useState(false);
  const clear = () => {setResult(undefined); setError('');};
  const edit = (i: number, field: keyof EvidenceContextRecord, value: string) => {
    clear(); setSample(false); setRecords(prev => prev.map((r,j) => i===j ? {...r,[field]:value} : r));
  };
  const parts = claim.split(/[;\n]+/).filter(p => p.trim());
  const invalid = parts.length < 1 || parts.length > 4 || records.some(r => !r.passage.trim());
  async function run() {
    clear(); setBusy(true);
    try {setResult(await runEvidenceContext(claim, records));}
    catch (e) {setError(e instanceof Error ? e.message : 'Context review failed.');}
    finally {setBusy(false);}
  }
  function demo() {
    clear(); setSample(true); setClaim('The fictional river bridge reopened on Monday.');
    setRecords([
      {question:'When did the fictional river bridge reopen?', passage:'Maintenance work was completed, but the reopening date was not announced.'},
      {question:'What was the inspection schedule?', passage:'The fictional river bridge reopened on Monday.'},
      {question:'Did the fictional river bridge reopen on Monday?', passage:'The transport department held a budget meeting.'},
    ]);
  }
  function useInvestigation() {
    if (!investigation?.evidence.length) return;
    clear(); setSample(investigation.mode==='demo'); setClaim(investigation.claim);
    setRecords(investigation.evidence.slice(0,12).map(e => ({passage:e.text, question:''})));
  }
  return <section id="evidence-context" className="ox-card p-5 space-y-5">
    <div className="flex gap-2 items-center"><BookOpen size={19} className="text-blue-700"/><h2 className="text-lg font-semibold">Question-aware evidence triage</h2></div>
    <p className="text-sm text-slate-600">Prioritize passages for manual review. Attach an optional research question to each answer; questions affect search rank, never the passage-only reasoning result.</p>
    <div className="flex flex-wrap gap-2">
      <button disabled={busy} onClick={demo} className="rounded-lg border px-3 py-2 text-sm">Load fictional example</button>
      {!!investigation?.evidence.length && <button disabled={busy} onClick={useInvestigation} className="rounded-lg border px-3 py-2 text-sm">Use {investigation.evidence.length>12?'first 12':'current'} investigation passages</button>}
    </div>
    {sample && <p className="text-sm text-amber-800">Fictional example, not real evidence.</p>}
    <label className="block text-sm font-medium" htmlFor="context-claim">Claim (up to 4 parts, separated by semicolons or new lines)</label>
    <textarea id="context-claim" rows={3} value={claim} maxLength={2000} disabled={busy} onChange={e=>{clear();setSample(false);setClaim(e.target.value);}} className="w-full rounded-xl border bg-slate-50 p-3"/>
    {records.map((r,i)=><div className="space-y-2 rounded-xl border p-3" key={i}>
      <div className="flex justify-between items-center"><p className="text-sm font-medium">Evidence {i+1}</p><button disabled={busy||records.length===1} aria-label={`Remove evidence ${i+1}`} onClick={()=>{clear();setSample(false);setRecords(prev=>prev.filter((_,j)=>j!==i));}} className="rounded-lg p-2 disabled:opacity-40"><Trash2 size={16}/></button></div>
      <label className="block text-xs text-slate-600" htmlFor={`question-${i}`}>Research question (optional, not evidence)</label>
      <input id={`question-${i}`} value={r.question} maxLength={500} disabled={busy} onChange={e=>edit(i,'question',e.target.value)} className="w-full rounded-lg border p-2 text-sm"/>
      <label className="block text-xs text-slate-600" htmlFor={`answer-${i}`}>Exact source passage</label>
      <textarea id={`answer-${i}`} value={r.passage} maxLength={2000} rows={3} disabled={busy} onChange={e=>edit(i,'passage',e.target.value)} className="w-full rounded-lg border p-2 text-sm"/>
    </div>)}
    <div className="flex gap-3 flex-wrap">
      <button disabled={busy||records.length===12} onClick={()=>{clear();setSample(false);setRecords(prev=>[...prev,empty()]);}} className="flex items-center gap-2 rounded-lg border px-3 py-2 text-sm disabled:opacity-40"><Plus size={16}/> Add passage ({records.length}/12)</button>
      <button disabled={busy||invalid} onClick={()=>void run()} className="primary-button">{busy?'Reviewing…':'Rank and inspect evidence'}</button>
    </div>
    {error&&<p role="alert" className="text-red-800 text-sm">{error}</p>}
    {result&&<div className="space-y-4" aria-live="polite">
      <p className="text-sm text-slate-600">{result.unique_passages} unique normalized passages / {result.records.length} records. Duplicates are not independent evidence.</p>
      {result.parts.map((part,i)=><div key={i} className="space-y-3">
        <h3 className="font-semibold break-words">{part.claim}</h3>
        {part.rows.map(row=>{
          const record=result.records.find(r=>r.id===row.evidence_id)!;
          return <article key={row.evidence_id} className="space-y-3 rounded-lg border p-3 text-sm">
            <div className="flex flex-wrap justify-between gap-2"><span className="font-medium">{row.evidence_id} · {status[row.match_status]}</span><span className="text-slate-600">Answer rank: {row.answer_rank??'—'} → Context rank: {row.context_rank??'—'}</span></div>
            {record.question&&<div className="rounded-lg bg-slate-50 p-2"><p className="text-xs text-slate-500">Question metadata (not evidence)</p><Highlight text={record.question} spans={row.question_spans}/></div>}
            <div><p className="text-xs text-slate-500">Exact answer</p><Highlight text={record.passage} spans={row.answer_spans}/></div>
            {row.match_status==='question_only'&&<p className="bg-amber-50 rounded-lg p-2 text-amber-900">The question matches the claim, but the answer has no matching terms. Check the original source.</p>}
            {!!row.missing_answer_terms.length&&<p className="text-xs text-slate-600 break-words">Claim terms absent from answer: {row.missing_answer_terms.join(', ')}. Absence is not disproof; paraphrases may use other words.</p>}
            <ReasoningResult result={row.relation}/>
            <p className="text-xs text-slate-500">Passage fingerprint: {record.normalized_sha256.slice(0,16)}…</p>
          </article>;
        })}
      </div>)}
      <details><summary className="cursor-pointer text-sm font-medium">Method and limitations</summary><ul className="list-disc pl-5 text-xs text-slate-600 space-y-1 mt-2">{result.limitations.map(t=><li key={t}>{t}</li>)}</ul></details>
    </div>}
    <div className="border-t pt-4 space-y-3">
      <h3 className="font-semibold">Public pilot retrieval benchmark</h3>
      <p className="text-sm text-slate-600">591 English claim–question–answer records. Known attached record rank, not verification accuracy.</p>
      <div className="overflow-x-auto"><table className="w-full text-sm">
        <thead><tr className="text-left border-b"><th className="py-2 pr-3">Pool</th><th className="pr-3">Answer only · top 1</th><th className="pr-3">Question-aware · top 1</th><th>Rank regressions</th></tr></thead>
        <tbody>{[{name:'591 records',data:benchmark.full_pool},{name:'12 records',data:benchmark.bounded_12}].map(({name,data})=><tr key={name} className="border-b"><td className="py-2 pr-3">{name}</td><td className="pr-3">{data.answer_only.hit_at_1}/{data.queries} ({percent(data.answer_only.hit_at_1,data.queries)})</td><td className="pr-3 font-medium">{data.question_aware.hit_at_1}/{data.queries} ({percent(data.question_aware.hit_at_1,data.queries)})</td><td>{data.regressed}</td></tr>)}</tbody>
      </table></div>
      <details><summary className="cursor-pointer text-sm font-medium">Benchmark limitations</summary><ul className="mt-2 list-disc pl-5 text-xs space-y-1 text-slate-600">{benchmark.limitations.map(l=><li key={l}>{l}</li>)}</ul></details>
    </div>
  </section>;
}
