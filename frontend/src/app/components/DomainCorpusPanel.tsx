import { ClipboardList, ExternalLink, ShieldCheck } from 'lucide-react';
import pilot from '../data/domainSourcePilotReport.json';
import intake from '../data/domainReleaseIntakeReport.json';

export function DomainCorpusPanel() {
  const goal = 3 * 3 * (intake.minima.calibration_pairs_per_language_label + intake.minima.heldout_pairs_per_language_label);
  return <section className="ox-card p-5 space-y-4" aria-labelledby="domain-corpus-heading">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 id="domain-corpus-heading" className="text-lg font-semibold flex gap-2 items-center"><ClipboardList size={20} className="text-blue-700"/> Domain evidence collection</h2>
        <p className="text-sm text-slate-600 mt-1">Recorded public annotation pilot and independent private release intake. No claim verdict or model prediction is used as a pair label.</p></div>
      <span className="bg-amber-50 text-amber-900 border border-amber-200 rounded-lg px-3 py-1.5 text-xs font-medium">Private release blocked</span>
    </div>
    <div className="grid sm:grid-cols-3 gap-3">
      <div className="rounded-xl border p-3"><p className="text-xs text-slate-600">Public research candidates</p><p className="mt-1 font-bold text-2xl tabular-nums">{pilot.pilot.candidate_rows.toLocaleString('en-IN')}</p><p className="text-xs text-slate-600">English · {pilot.pilot.india_location_as_supplied} India-tagged cases</p></div>
      <div className="rounded-xl border p-3"><p className="text-xs text-slate-600">Known AVeriTeC exposure records</p><p className="mt-1 font-bold text-2xl tabular-nums">{pilot.exposure.rows.toLocaleString('en-IN')}</p><p className="text-xs text-slate-600">Pinned inventory required by release gate</p></div>
      <div className="rounded-xl border p-3"><p className="text-xs text-slate-600">Fresh reviewed private pairs</p><p className="mt-1 font-bold text-2xl tabular-nums">{intake.self_attested_reviewed_rows}/{goal.toLocaleString('en-IN')}</p><p className="text-xs text-slate-600">Human review remains outstanding</p></div>
    </div>
    <div className="grid sm:grid-cols-2 gap-3 text-sm">
      <div className="rounded-xl border p-3"><p className="font-medium">Public annotation pilot</p><p className="mt-1 text-slate-600">{pilot.pilot.identity_groups} distinct heuristic identity groups; extractive upstream QA answers with source references. CC BY-NC 4.0 research use only. Source rights, fidelity and dates are not independently verified.</p></div>
      <div className="rounded-xl border p-3"><p className="font-medium">Private custodian workflow</p><ol className="list-decimal pl-5 mt-1 space-y-1 text-slate-600"><li>Collect rights-cleared claims and evidence.</li><li>Generate separate blinded reviewer packets.</li><li>Resolve disagreements with a third reviewer.</li><li>Audit resolved corpus against known exposure.</li></ol></div>
    </div>
    <div className="flex gap-2 items-start bg-slate-50 border rounded-lg p-3 text-sm"><ShieldCheck size={19} className="shrink-0 mt-0.5 text-blue-700"/><p>The standalone offline reviewer does not upload or store packets on OriginX servers. Use the local custodian tools; do not upload sensitive holdout data here. Public pilot records are ineligible for the private release corpus. This dashboard displays recorded aggregate results, not live reviewer progress.</p></div>
    <a className="inline-flex text-sm text-blue-700 gap-1 items-center underline" href="https://github.com/abhishekpathak17052005/OriginX/blob/main/docs/DOMAIN_CORPUS_COLLECTION.md" target="_blank" rel="noreferrer">Collection, reviewer setup and local replay instructions <ExternalLink size={14}/></a>
  </section>;
}
