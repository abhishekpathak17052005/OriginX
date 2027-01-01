import { FlaskConical, ShieldAlert, ExternalLink } from 'lucide-react';
import experiment from '../data/originxTrainingSummary.json';

const percent = (correct: number, total: number) => `${(100 * correct / total).toFixed(1)}%`;
const test = experiment.test;
const models = [['Frozen base', test.frozen], ['Trained adapter', test.adapted]] as const;

export function NliTrainingPanel() {
  return <section aria-labelledby="nli-training-heading" className="ox-card space-y-4 p-5">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h2 id="nli-training-heading" className="flex items-center gap-2 font-semibold"><FlaskConical size={19} className="text-blue-700"/> OriginX multilingual training experiment</h2>
        <p className="mt-1 text-sm text-slate-600">Recorded CPU training on authored English, Hindi and Marathi evidence pairs. The adapter is not used in live investigations.</p>
      </div>
      <span className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-900">Experimental · not deployed</span>
    </div>
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      {([['Training pairs', experiment.rows.train], ['Validation pairs', experiment.rows.validation], ['Held-out test pairs', experiment.rows.test], ['Trainable parameters', experiment.trainable_parameters.toLocaleString('en-IN')]] as const).map(([label, count]) => <div className="rounded-xl border p-3" key={label}>
        <p className="text-xs text-slate-600">{label}</p><p className="mt-1 text-xl font-bold tabular-nums">{count}</p>
      </div>)}
    </div>
    <p className="text-sm text-slate-600">Epoch {experiment.selected_epoch} selected on validation macro F1 before evaluating the three held-out source groups. Same confidence gate for both models.</p>
    <div className="overflow-x-auto">
      <table className="w-full min-w-[650px] text-left text-sm">
        <caption className="pb-2 text-left font-medium">Event-held-out test results</caption>
        <thead className="bg-slate-100 text-xs text-slate-600"><tr><th scope="col" className="p-2">Model</th><th scope="col" className="p-2">Ungated accuracy</th><th scope="col" className="p-2">Macro F1 (ungated)</th><th scope="col" className="p-2">Gated accuracy (all)</th><th scope="col" className="p-2">Gated coverage</th><th scope="col" className="p-2">Gated false support¹</th></tr></thead>
        <tbody>{models.map(([name, m]) => <tr key={name} className="border-b border-slate-100">
          <th scope="row" className="p-2 font-medium">{name}</th>
          <td className="p-2">{percent(m.top1.correct,m.top1.total)} ({m.top1.correct}/{m.top1.total})</td>
          <td className="p-2">{m.top1.macro_f1.toFixed(3)}</td>
          <td className="p-2">{percent(m.runtime_gate.correct,m.runtime_gate.total)}</td>
          <td className="p-2">{percent(m.runtime_gate.decided,m.runtime_gate.total)}</td>
          <td className="p-2">{m.runtime_gate.contradiction_as_entailment}</td>
        </tr>)}</tbody>
      </table>
      <p className="mt-2 text-xs text-slate-500">¹ Contradiction gold labels predicted as entailment. Gated accuracy counts unresolved pairs as incorrect; lower coverage can hide errors.</p>
    </div>
    <div className="flex gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950">
      <ShieldAlert size={19} className="mt-0.5 shrink-0"/><p>Keep the frozen baseline. This is a small author-labeled pilot, not an independently verified misinformation benchmark. The subsequent external regression failed its research screen; independent annotation review is pending.</p>
    </div>
    <a href="https://github.com/abhishekpathak17052005/OriginX/tree/main/backend/model_adapters/originx-nli-v1" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-sm text-blue-700 underline">Training report and reproducible adapter <ExternalLink size={14}/></a>
  </section>;
}
