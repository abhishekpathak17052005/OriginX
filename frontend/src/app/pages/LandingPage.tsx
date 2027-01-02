import { useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { ArrowUpRight, ArrowRight, Search, ShieldCheck, Network, ScanText, Globe2, Fingerprint, Check, Menu, X } from 'lucide-react';
import { useLanguage } from '../components/LanguageContext';

export function LandingPage() {
  const [claim, setClaim] = useState('');
  const [menuOpen, setMenuOpen] = useState(false);
  const navigate = useNavigate();
  const { t } = useLanguage();
  const examples = ['Does drinking coffee cause dehydration?', 'Can the Great Wall be seen from space?', 'Do electric cars have lower lifetime emissions?'];
  return (
    <div className="origin-landing">
      <nav className="site-nav" aria-label="Main navigation">
        <Link className="brand" to="/"><span className="brand-mark"><Fingerprint size={25} /></span>Origin<span className="brand-x">X</span><span className="brand-divider" /><span className="brand-caption">Clarity starts here.</span></Link>
        <div className={`site-links ${menuOpen ? 'is-open' : ''}`}><a href="#approach" onClick={() => setMenuOpen(false)}>How it works</a><a href="#toolkit" onClick={() => setMenuOpen(false)}>The toolkit</a><Link to="/investigation-brief">Try the demo</Link><Link to="/trending">{t('navTrending')}</Link></div>
        <Link to="/dashboard" className="nav-cta">Open workspace <ArrowUpRight size={16} /></Link>
        <button className="mobile-menu" onClick={() => setMenuOpen(!menuOpen)} aria-label="Toggle navigation" aria-expanded={menuOpen}>{menuOpen ? <X /> : <Menu />}</button>
      </nav>
      <main>
        <section className="hero-grid">
          <div className="hero-copy">
            <span className="eyebrow"><span className="status-dot" /> AN INDEPENDENT LOOK AT THE EVIDENCE</span>
            <h1>Less noise.<br />More <span className="serif-accent">perspective.</span></h1>
            <p className="hero-description">Behind every headline is a bigger story. Trace claims, connect sources, and understand the evidence before you share.</p>
            <form className="claim-composer" onSubmit={(event) => { event.preventDefault(); if (claim.trim()) navigate('/verify', { state: { claim: claim.trim(), autoAnalyze: true } }); }}>
              <label htmlFor="hero-claim"><Search size={17} /> What would you like to verify?</label>
              <textarea id="hero-claim" value={claim} onChange={event => setClaim(event.target.value)} placeholder="Paste a claim or a headline you're curious about…" rows={3} required />
              <div className="composer-bottom"><span><ShieldCheck size={15} /> Evidence over assumptions</span><button className="primary-button" type="submit" disabled={!claim.trim()}>Investigate claim <ArrowRight size={17} /></button></div>
            </form>
            <div className="try-row"><span>TRY A QUESTION</span>{examples.map((example, index) => <button key={example} onClick={() => { setClaim(example); document.getElementById('hero-claim')?.focus(); }}>{['Coffee & hydration', 'The Great Wall', 'Electric vehicles'][index]} <ArrowUpRight size={12} /></button>)}</div>
          </div>
          <div className="hero-art" aria-label="Illustration of a claim connected to supporting and conflicting evidence">
            <div className="art-heading"><span>FOLLOW THE EVIDENCE</span><span>01 / ORIGINX</span></div>
            <div className="orbit orbit-one" /><div className="orbit orbit-two" />
            <svg className="evidence-lines" viewBox="0 0 500 500" aria-hidden="true"><path d="M250 245 L105 125 M250 245 L400 140 M250 245 L115 350 M250 245 L380 370" /></svg>
            <div className="source-node source-one"><span className="node-icon"><Globe2 size={18} /></span><div><strong>Original source</strong><small>Find where it began</small></div></div>
            <div className="source-node source-two"><span className="node-icon lavender"><ScanText size={18} /></span><div><strong>Independent coverage</strong><small>Compare the reporting</small></div></div>
            <div className="central-node"><Fingerprint size={39} strokeWidth={1.4} /><strong>The claim</strong><span>A starting point, not a verdict</span></div>
            <div className="source-node source-three"><span className="node-icon"><Check size={18} /></span><div><strong>Supporting evidence</strong><small>See what holds up</small></div></div>
            <div className="source-node source-four"><span className="node-icon peach"><Search size={18} /></span><div><strong>A different perspective</strong><small>Understand the gaps</small></div></div>
            <div className="art-footnote"><span className="status-dot" /> Connected context. Clearer decisions.<span>ILLUSTRATION</span></div>
          </div>
        </section>
        <div className="principle-strip"><span>BUILT FOR A MORE INFORMED INTERNET</span><p><ShieldCheck size={18} /> Evidence-led analysis</p><p><Globe2 size={18} /> Multiple perspectives</p><p><Network size={18} /> Traceable connections</p></div>
        <section id="approach" className="approach-section">
          <div className="section-heading"><div><span className="eyebrow">A LITTLE CURIOSITY GOES A LONG WAY</span><h2>From “is that true?”<br />to <span className="serif-accent">“here’s the context.”</span></h2></div><p>No black boxes. Explore the sources, understand the connections, and make your own informed judgment.</p></div>
          <div className="step-grid">{[
            { number: '01', icon: Search, title: 'Start with a question', copy: 'Bring a headline, a claim, or text from an image. Give your curiosity somewhere to go.' },
            { number: '02', icon: Network, title: 'Connect the evidence', copy: 'Compare coverage, explore related claims, and follow the trail back to its sources.' },
            { number: '03', icon: ShieldCheck, title: 'See the bigger picture', copy: 'Read the analysis alongside its evidence and limitations. Context makes all the difference.' },
          ].map(step => <article className="step-card" key={step.number}><div className="step-top"><span>{step.number}</span><step.icon size={23} strokeWidth={1.5} /></div><h3>{step.title}</h3><p>{step.copy}</p></article>)}</div>
        </section>
        <section id="toolkit" className="toolkit-section"><div className="section-heading"><div><span className="eyebrow">YOUR INVESTIGATION TOOLKIT</span><h2>Look a little <span className="serif-accent">closer.</span></h2></div><Link to="/dashboard" className="text-link">Explore your workspace <ArrowUpRight size={18} /></Link></div><div className="tool-grid">{[
          { icon: Fingerprint, title: 'Claim DNA', copy: 'Explore how claims relate, evolve, and repeat across different stories.', path: '/claim-dna', label: 'FIND THE PATTERNS', tone: 'mint' },
          { icon: Network, title: 'Evidence intelligence', copy: 'Turn scattered sources into a connected view of the evidence.', path: '/evidence-graph', label: 'CONNECT THE DOTS', tone: 'lavender' },
          { icon: Globe2, title: 'URL investigation', copy: 'Take a closer look at the website behind a story before you trust it.', path: '/url-investigation', label: 'KNOW THE SOURCE', tone: 'peach' },
        ].map(tool => <Link className={`tool-card ${tool.tone}`} key={tool.path} to={tool.path}><div className="tool-top"><tool.icon size={30} strokeWidth={1.4} /><ArrowUpRight size={22} /></div><span className="eyebrow">{tool.label}</span><h3>{tool.title}</h3><p>{tool.copy}</p></Link>)}</div></section>
        <section className="closing-note"><Fingerprint size={34} /><h2>A better-informed world<br />starts with <span className="serif-accent">a better question.</span></h2><Link className="primary-button" to="/verify">Start your first investigation <ArrowRight size={17} /></Link><p>AI-assisted analysis is a starting point. Always review the sources.</p></section>
      </main>
      <footer className="site-footer"><Link className="brand" to="/"><Fingerprint size={22} /> OriginX</Link><span>A little less certainty. A lot more understanding.</span><Link to="/settings">{t('navSettings')} <ArrowUpRight size={14} /></Link></footer>
    </div>
  );
}
