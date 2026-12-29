import { useState } from 'react';
import { Dna, FlaskConical, Loader2 } from 'lucide-react';
import { Sidebar } from '../components/Sidebar';
import { ClaimDnaPanel } from '../components/ClaimDnaPanel';
import { compareClaimDna, type ClaimDna, type ClaimDnaMode } from '../services/api';

const SAMPLE = [
  'Metro service will be suspended for 2 hours tomorrow due to maintenance.',
  'रखरखाव के लिए कल मेट्रो सेवा 2 घंटे बंद रहेगी।',
  'देखभालीसाठी उद्या मेट्रो सेवा २ तास बंद राहील.',
  'Metro service will be suspended for 24 hours tomorrow due to maintenance.',
  'Metro service will not be suspended tomorrow due to maintenance.',
  'The city library will open next Monday.',
].join('\n');

export function ClaimDnaLab() {
  const [mode, setMode] = useState<ClaimDnaMode>('auto');
  const [input, setInput] = useState('');
  const [source, setSource] = useState('submitted');
  const [result, setResult] = useState<ClaimDna>();
  const [resultSource, setResultSource] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const lines = input.split('\n').map(s => s.trim()).filter(Boolean);

  const analyze = async () => {
    setBusy(true);
    setError('');
    setResult(undefined);
    try {
      setResult(await compareClaimDna(lines, mode));
      setResultSource(source);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Variant analysis failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A]">
      <Sidebar />
      <main className="ml-64 p-6 lg:p-10 max-w-[1400px] space-y-6">
        <header>
          <p className="text-[#2563EB] flex items-center gap-2 text-xs font-semibold uppercase tracking-wider">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-[#EFF6FF] text-[#2563EB]">
              <Dna className="w-4 h-4" />
            </span>
            OriginX Intelligence
          </p>
          <h1 className="text-3xl font-bold mt-3 text-[#0F172A]">Claim DNA Lab</h1>
          <p className="text-[#64748B] mt-2 max-w-2xl">
            Compare English, Hindi and Marathi narrative variants using local semantic matching and explainable text signals. No external inference API.
          </p>
        </header>

        <section className="ox-card p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label htmlFor="variants" className="font-semibold text-[#0F172A]">
              Narrative variants (one per line)
            </label>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setInput(SAMPLE);
                setSource('synthetic demo');
                setResult(undefined);
                setError('');
              }}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-[#BFDBFE] bg-[#EFF6FF] text-[#2563EB] text-sm font-medium hover:bg-[#DBEAFE] transition-colors disabled:opacity-50"
            >
              <FlaskConical className="w-4 h-4" /> Load synthetic demo
            </button>
          </div>

          <textarea
            id="variants"
            disabled={busy}
            value={input}
            onChange={event => {
              setInput(event.target.value);
              setSource('submitted');
              setResult(undefined);
            }}
            rows={7}
            placeholder="Paste two or more observed claim versions…"
            className="w-full rounded-xl p-4 border border-[#E2E8F0] bg-[#F8FAFC] text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15 outline-none transition-all"
          />

          <div className="flex flex-wrap gap-3 items-center">
            <label htmlFor="dna-mode" className="text-sm font-medium text-[#0F172A]">
              Comparison engine
            </label>
            <select
              id="dna-mode"
              value={mode}
              disabled={busy}
              onChange={e => {
                setMode(e.target.value as ClaimDnaMode);
                setResult(undefined);
                setError('');
              }}
              className="rounded-lg border border-[#E2E8F0] bg-white px-3 py-2 text-sm text-[#0F172A] focus:border-[#2563EB] outline-none"
            >
              <option value="auto">Auto — semantic + lexical when available</option>
              <option value="semantic">Semantic — requires local model</option>
              <option value="lexical">Lexical — token overlap only</option>
            </select>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[#E2E8F0]">
            <p className="text-xs text-[#64748B] tabular-nums">
              {lines.length} variants · {source === 'synthetic demo' ? 'Fictional demonstration data' : 'User-submitted data; not independently verified'}
            </p>
            <button
              disabled={busy || lines.length < 2 || lines.length > 100 || lines.some(line => line.length > 10000)}
              type="button"
              onClick={() => void analyze()}
              className="inline-flex items-center gap-2 rounded-lg bg-[#2563EB] hover:bg-[#1D4ED8] text-white px-5 py-2.5 text-sm font-semibold transition-all disabled:opacity-50"
            >
              {busy && <Loader2 className="w-4 h-4 animate-spin" />}
              {busy ? 'Comparing…' : 'Compare variants'}
            </button>
          </div>

          <p className="text-xs text-[#64748B]">
            Maximum 100 variants. Scores suggest related narratives, not fact-checks, translations or proof of causation. Inputs are not persisted by this endpoint.
          </p>

          {error && (
            <div role="alert" className="ox-error-banner">
              <span>{error}</span>
            </div>
          )}
        </section>

        {result && (
          <div className="space-y-3">
            <span className="ox-badge bg-[#fef3c7] text-[#92400e] border border-[#fde68a]">
              Input provenance: {resultSource}
            </span>
            <ClaimDnaPanel dna={result} />
          </div>
        )}
      </main>
    </div>
  );
}
