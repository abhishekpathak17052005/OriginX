import { lazy, Suspense, useState } from 'react';
import { FlaskConical, Loader2, Network, Search } from 'lucide-react';
import { Sidebar } from '../components/Sidebar';
import { investigateEvidence, type EvidenceGraph } from '../services/api';

const EvidenceGraphPanel = lazy(() =>
  import('../components/EvidenceGraphPanel').then(m => ({ default: m.EvidenceGraphPanel }))
);

export function EvidenceGraphLab() {
  const [claim, setClaim] = useState('');
  const [variants, setVariants] = useState('');
  const [result, setResult] = useState<EvidenceGraph>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const lines = variants.split('\n').map(v => v.trim()).filter(Boolean);
  const invalid = !claim.trim() || claim.length > 5000 || lines.length > 12 || lines.some(v => v.length > 5000);

  async function run(mode: 'live' | 'synthetic') {
    setBusy(true);
    setError('');
    setResult(undefined);
    try {
      const data = await investigateEvidence(
        mode === 'live'
          ? { mode, claim: claim.trim(), variants: lines }
          : { mode }
      );
      setResult(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Evidence graph could not be generated.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A]">
      <Sidebar />
      <main className="ml-64 max-w-[1540px] p-6 lg:p-10 space-y-6">
        <header>
          <p className="text-[#2563EB] flex items-center gap-2 text-xs font-semibold uppercase tracking-wider">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-[#EFF6FF] text-[#2563EB]">
              <Network className="w-4 h-4" />
            </span>
            OriginX Intelligence
          </p>
          <h1 className="text-3xl font-bold mt-3 text-[#0F172A]">Evidence Intelligence</h1>
          <p className="text-[#64748B] mt-2 max-w-2xl">
            Investigate a claim through source passages, published dates and possible shared reporting.
          </p>
        </header>

        <section className="ox-card p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label htmlFor="investigation-claim" className="font-semibold text-[#0F172A]">
              Primary claim
            </label>
            <button
              type="button"
              disabled={busy}
              className="inline-flex items-center gap-2 rounded-lg border border-[#BFDBFE] bg-[#EFF6FF] text-[#2563EB] px-3.5 py-2 text-sm font-medium hover:bg-[#DBEAFE] transition-colors disabled:opacity-50"
              onClick={() => void run('synthetic')}
            >
              <FlaskConical className="w-4 h-4" /> Run fictional demo
            </button>
          </div>

          <textarea
            id="investigation-claim"
            disabled={busy}
            rows={3}
            value={claim}
            maxLength={5000}
            onChange={e => {
              setClaim(e.target.value);
              setError('');
              setResult(undefined);
            }}
            placeholder="Enter a claim you want to investigate"
            className="w-full rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-3.5 text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15 transition-all"
          />

          <div className="space-y-2">
            <label htmlFor="investigation-variants" className="text-sm font-medium text-[#0F172A]">
              Related narrative variants (optional)
            </label>
            <textarea
              id="investigation-variants"
              disabled={busy}
              rows={3}
              value={variants}
              onChange={e => {
                setVariants(e.target.value);
                setError('');
                setResult(undefined);
              }}
              placeholder="One variant per line — up to 12"
              className="w-full rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-3.5 text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15 transition-all"
            />
          </div>

          <div className="flex flex-wrap justify-between items-center gap-3 pt-2 border-t border-[#E2E8F0]">
            <p className="text-xs text-[#64748B] max-w-xl">
              Live search sends the primary claim to configured NewsAPI (English results). Variants are compared locally and not sent to NewsAPI. The lab does not persist your inputs.
            </p>
            <button
              type="button"
              onClick={() => void run('live')}
              disabled={busy || invalid}
              className="inline-flex items-center gap-2 bg-[#2563EB] hover:bg-[#1D4ED8] text-white rounded-lg px-5 py-2.5 text-sm font-semibold transition-all disabled:opacity-50"
            >
              {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />}
              {busy ? 'Investigating…' : 'Investigate live evidence'}
            </button>
          </div>

          {error && (
            <div role="alert" className="ox-error-banner">
              <span>{error}</span>
            </div>
          )}

          {busy && (
            <div role="status" className="rounded-xl border border-[#BFDBFE] bg-[#EFF6FF] p-4 flex items-center gap-3 text-sm text-[#2563EB]">
              <Loader2 className="w-4 h-4 animate-spin flex-shrink-0" />
              Building the evidence graph…
            </div>
          )}
        </section>

        {result && (
          <Suspense
            fallback={
              <div className="ox-card p-6 space-y-3">
                <div className="h-5 w-48 rounded ox-skeleton" />
                <div className="h-64 w-full rounded-xl ox-skeleton" />
              </div>
            }
          >
            <EvidenceGraphPanel graph={result} />
          </Suspense>
        )}
      </main>
    </div>
  );
}
