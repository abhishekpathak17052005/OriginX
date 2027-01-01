import { Database, ExternalLink, ShieldAlert } from 'lucide-react';
import intake from '../data/averitecImportReport.json';
import retrieval from '../data/averitecRetrievalReport.json';
const number = (n: number) => n.toLocaleString('en-IN');
const percent = (n: number) => `${(100*n).toFixed(1)}%`;
const partitionRows = [
  ['Training candidates', intake.research_partitions.train_candidate],
  ['Public development diagnostic', intake.research_partitions.development_diagnostic],
  ['Quarantined (quality or overlap)', intake.research_partitions.quarantine],
] as const;
const variants = [
  ['BM25 · answer only', retrieval.metrics.answer_only.overall],
  ['BM25 · question + answer', retrieval.metrics.question_and_answer.overall],
] as const;

export function ExternalResearchPanel() {
  const dev = intake.upstream_splits.dev;
  return <section aria-labelledby="external-research-heading" className="ox-card p-5 space-y-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 id="external-research-heading" className="flex items-center gap-2 font-semibold"><Database size={19} className="text-blue-700"/> External fact-check research</h2>
        <p className="mt-1 text-sm text-slate-600">Recorded import of AVeriTeC's published train and development corpus. Third-party claims and evidence remain local to the research workspace.</p></div>
      <span className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-900">Noncommercial research · not deployed</span>
    </div>
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      {([['Real-world cases',intake.input.cases],['Annotated QA answers',intake.input.qa_answers],['Usable sourced answers',intake.input.usable_sourced_qa_answers],['India-tagged cases',intake.input.location_IN_as_supplied]] as const).map(([label,n])=><div key={label} className="rounded-xl border p-3"><p className="text-xs text-slate-600">{label}</p><p className="mt-1 text-2xl font-bold tabular-nums">{number(n)}</p></div>)}
    </div>
    <div className="overflow-x-auto">
      <table className="w-full min-w-[440px] text-left text-sm">
        <caption className="pb-2 text-left font-medium">Conservative research partitions</caption>
        <thead className="bg-slate-100 text-xs text-slate-600"><tr><th scope="col" className="p-2">Partition</th><th scope="col" className="p-2">Cases</th><th scope="col" className="p-2">Usable sourced QA</th></tr></thead>
        <tbody>{partitionRows.map(([name,m])=><tr key={name} className="border-b border-slate-100"><th scope="row" className="p-2 font-medium">{name}</th><td className="p-2">{number(m.cases)}</td><td className="p-2">{number(m.usable_sourced_qa_answers)}</td></tr>)}</tbody>
      </table>
      <p className="mt-2 text-xs text-slate-500">{intake.leakage_audit.cross_split_identity_components} identity components cross train/development; {intake.leakage_audit.train_cases_held_for_component_shared_evidence} training cases are held because their components share evidence URLs with development. Quality and overlap reasons may intersect. Heuristics do not exclude all possible semantic leakage.</p>
    </div>
    <div className="overflow-x-auto">
      <table className="w-full min-w-[510px] text-left text-sm">
        <caption className="pb-2 text-left font-medium">Curated QA retrieval diagnostic · {retrieval.queries}/{dev.cases} eligible development queries</caption>
        <thead className="bg-slate-100 text-xs text-slate-600"><tr><th scope="col" className="p-2">Fixed lexical ranker</th><th scope="col" className="p-2">Hit@1</th><th scope="col" className="p-2">Hit@5</th><th scope="col" className="p-2">Recall@10</th><th scope="col" className="p-2">MRR@10</th></tr></thead>
        <tbody>{variants.map(([name,m])=><tr key={name} className="border-b border-slate-100"><th scope="row" className="p-2 font-medium">{name}</th><td className="p-2">{percent(m.hit_at_k['1'])}</td><td className="p-2">{percent(m.hit_at_k['5'])}</td><td className="p-2">{percent(m.macro_recall_at_k['10'])}</td><td className="p-2">{m.mrr_at_10.toFixed(3)}</td></tr>)}</tbody>
      </table>
      <p className="mt-2 text-xs text-slate-500">Hit@k: at least one case-attached QA retrieved. Recall@k: mean fraction of annotated QA retrieved per claim. MRR@10: mean reciprocal rank of the first attached QA. Results use {number(retrieval.unique_qa_documents)} curated QA documents; other relevance is unlabeled.</p>
    </div>
    <div className="flex gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950"><ShieldAlert size={19} className="mt-0.5 shrink-0"/><p>Curated QA retrieval is not live web retrieval, fact-check accuracy or NLI accuracy. AVeriTeC case verdicts are not pair labels. India tags are location metadata, not Hindi/Marathi coverage. No external model is trained or promoted.</p></div>
    <div className="flex flex-wrap gap-3 text-sm">
      <a href="https://fever.ai/dataset/averitec.html" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-blue-700 underline">AVeriTeC source <ExternalLink size={14}/></a>
      <a href="https://creativecommons.org/licenses/by-nc/4.0/" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-blue-700 underline">CC BY-NC 4.0 <ExternalLink size={14}/></a>
      <a href="https://github.com/abhishekpathak17052005/OriginX/blob/main/docs/AVERITEC_RESEARCH.md" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-blue-700 underline">Protocol & reproduction <ExternalLink size={14}/></a>
    </div>
  </section>;
}
