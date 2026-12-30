import { ArrowRight, Download, ExternalLink, Fingerprint, Link2 } from 'lucide-react';
import type { ProvenanceReport } from '../services/api';
import { ReasoningResult } from './ReasoningResult';

export function ProvenancePanel({ report }: { report: ProvenanceReport }) {
  const names = new Map(report.documents.map(d => [d.id, d.title]));
  const title = (id: string) => names.get(id) ?? id;
  const readable = (s: string) => s.replaceAll('_', ' ');
  const download = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a'); a.href = url; a.download = 'originx-source-trail.json'; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return <section className="space-y-4">
    <div className="ox-card p-5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-xs text-amber-800 font-medium">{report.mode === 'synthetic' ? 'FICTIONAL SOURCE TRAIL' : report.mode === 'approved_fetch' ? 'APPROVED URL RETRIEVAL · metadata unverified' : 'SUBMITTED TEXT · metadata unverified'}</p><h2 className="text-lg font-semibold mt-2 break-words">{report.claim}</h2></div><button onClick={download} className="rounded-lg border px-3 py-2 text-sm flex items-center gap-2"><Download size={16}/> Export JSON</button></div>
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
        {[
          [report.coverage.documents, 'Document snapshots'],
          [report.reference_edges.length, 'Resolved references'],
          [report.coverage.possible_groups, 'Possible shared-source groups'],
          [report.coverage.unknown_dates, 'Unknown publication dates'],
        ].map(([value,label]) => <div className="border rounded-xl bg-slate-50 p-3" key={label}><div className="text-xs text-slate-500">{label}</div><strong className="text-2xl block mt-1">{value}</strong></div>)}
      </div>
      <p className="text-xs text-slate-500">{report.coverage.duplicate_observations} identical snapshot observation(s) collapsed · {report.coverage.passages_returned}/{report.coverage.passages_total} bounded passages returned.</p>
      {report.acquisition_status && <p className="text-sm font-medium">Retrieval: {readable(report.acquisition_status)}</p>}
      {report.failures.map(f => <p key={f.source_id} className="text-sm rounded-lg bg-amber-50 text-amber-900 p-3">{f.source_id}: {f.reason}</p>)}
    </div>
    <div className="grid lg:grid-cols-2 gap-3">
      <div className="ox-card p-4 space-y-2"><h3 className="font-semibold">Earliest possible dated observations</h3>{report.earliest_candidates.length ? report.earliest_candidates.map(id => <p key={id} className="text-sm break-words">{title(id)}</p>) : <p className="text-sm text-slate-500">No usable publication dates.</p>}<p className="text-xs text-slate-500">Overlapping timestamp/date intervals remain tied. Missing dates may precede all of these records; no true origin is established.</p></div>
      <div className="ox-card p-4 space-y-2"><h3 className="font-semibold">Primary-source review leads</h3>{report.primary_review_leads.length ? report.primary_review_leads.map(id => <p key={id} className="text-sm break-words">{title(id)}</p>) : <p className="text-sm text-slate-500">No declared primary or referenced document in this collection.</p>}<p className="text-xs text-slate-500">Declared primary roles or matched references are review leads, not verified primary sources.</p></div>
    </div>
    <div className="ox-card p-5 space-y-4">
      <h3 className="font-semibold flex items-center gap-2"><Link2 size={18}/> Reference trail</h3>
      <p className="text-sm text-slate-500">Arrows point from the referencing document to the referenced document. They do not establish copying or publication sequence.</p>
      {report.reference_edges.length === 0 && <p className="text-sm text-slate-500">No resolved references between these documents.</p>}
      {report.reference_edges.map((edge,i) => <div key={i} className="border rounded-lg p-3 grid sm:grid-cols-[1fr_auto_1fr] gap-2 items-center"><p className="text-sm font-medium break-words">{title(edge.source)}</p><div className="flex gap-1 items-center text-slate-500 text-xs"><span>{readable(edge.basis)}</span><ArrowRight size={15}/></div><p className="text-sm font-medium break-words">{title(edge.target)}</p></div>)}
      {report.unresolved_references.length > 0 && <details className="text-sm"><summary className="cursor-pointer font-medium">{report.unresolved_references.length} unresolved reference(s)</summary>{report.unresolved_references.map((ref,i) => <p className="text-xs mt-2 text-slate-600 break-all" key={i}>{title(ref.source)} · {ref.url ?? 'fictional reference'} · {readable(ref.reason)}</p>)}</details>}
      <h3 className="font-semibold pt-3 border-t">Possible shared-source groups</h3>
      {report.groups.map(group => <div key={group.id} className="border rounded-lg p-3"><p className="text-xs font-medium text-slate-500">{readable(group.status)}</p>{group.members.map(id => <p key={id} className="text-sm mt-1 break-words">{title(id)}</p>)}</div>)}
      {report.dependency_edges.map((edge,i) => <p key={i} className="text-xs text-slate-600 break-words">{title(edge.a)} ↔ {title(edge.b)}: {edge.reasons.map(readable).join(', ')}{edge.shingle_jaccard !== null ? ` (shingle overlap ${Math.round(edge.shingle_jaccard*100)}%)` : ''}</p>)}
    </div>
    <div className="space-y-3">
      {report.documents.map(d => <article key={d.id} className="ox-card p-5 space-y-3">
        <div className="flex items-start gap-3 justify-between"><div className="min-w-0"><h3 className="font-semibold break-words">{d.title}</h3><p className="text-xs text-slate-500 mt-1 break-words">{d.publisher ?? 'Publisher unknown'} · {d.publication.raw ?? 'Publication date unknown'} · {readable(d.publication.precision)} · declared role: {d.declared_role}</p></div>{d.url && <a href={d.url} target="_blank" rel="noopener noreferrer" className="flex gap-1 items-center text-blue-700 text-sm shrink-0"><ExternalLink size={16}/> Source</a>}</div>
        <p className="text-xs text-slate-500">{readable(d.acquisition)} · {readable(d.extraction)} · {d.body_characters.toLocaleString()} characters · {d.passages.length}/{d.passages_total} passages</p>
        <details className="border rounded-lg bg-slate-50 p-3 text-xs text-slate-600"><summary className="cursor-pointer flex items-center gap-2"><Fingerprint size={16}/> Snapshot fingerprints and metadata</summary><div className="space-y-2 mt-2"><p>Text SHA-256: <span className="font-mono break-all">{d.body_sha256}</span></p>{d.raw_sha256 && <p>Retrieved bytes SHA-256: <span className="font-mono break-all">{d.raw_sha256}</span> ({d.raw_bytes} bytes)</p>}{d.retrieved_at && <p>Retrieved: {d.retrieved_at}</p>}{d.declared_canonical && <p className="break-all">Page-declared canonical: {d.declared_canonical}</p>}{d.author && <p>Reported author: {d.author}</p>}{d.modified_at_raw && <p>Reported modified time: {d.modified_at_raw}</p>}<p>Hashes match content observations, not verified identity or authenticity.</p></div></details>
        {d.passages.map(p => <div key={p.start} className="border rounded-xl p-3 space-y-2"><p className="text-xs text-slate-500">Text offsets {p.start}–{p.end} (end exclusive){!p.complete_passage ? ' · incomplete excerpt' : ''}</p><p className="font-medium text-sm break-words">{p.excerpt}</p><ReasoningResult result={p.reasoning}/><details className="text-xs text-slate-500"><summary>Excerpt SHA-256</summary><p className="font-mono break-all mt-1">{p.excerpt_sha256}</p></details></div>)}
      </article>)}
    </div>
    <details className="ox-card p-4"><summary className="font-medium cursor-pointer">Limitations</summary><ul className="mt-3 list-disc pl-5 text-sm space-y-2 text-slate-600">{report.limitations.map(note => <li key={note}>{note}</li>)}</ul></details>
  </section>;
}
