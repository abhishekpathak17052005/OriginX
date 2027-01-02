import { Link, useLocation } from 'react-router';
import { useState, useEffect } from 'react';
import { LayoutDashboard, Search, History, Settings, Fingerprint, Newspaper, Link2, Dna, Network, Scale, Route, Activity, BellRing, ScanSearch, FlaskConical, FolderOpen, ListChecks, Menu, X } from 'lucide-react';
import { useLanguage } from './LanguageContext';

export function Sidebar() {
  const { pathname } = useLocation();
  const { t } = useLanguage();
  const [open, setOpen] = useState(false);
  useEffect(() => { setOpen(false); }, [pathname]);
  useEffect(() => {
    if (!open) return;
    const close = (event: KeyboardEvent) => { if (event.key === 'Escape') setOpen(false); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [open]);
  const groups = [
    { title: 'WORKSPACE', items: [
      { icon: ListChecks, label: 'Investigation brief', path: '/investigation-brief' },
      { icon: FlaskConical, label: 'Media & narrative demo', path: '/demo' },
      { icon: ListChecks, label: 'Investigation agent', path: '/investigation-agent' },
      { icon: FolderOpen, label: 'Private investigations', path: '/investigations' },
      { icon: LayoutDashboard, label: t('navDashboard'), path: '/dashboard' },
      { icon: Newspaper, label: t('navTrending'), path: '/trending' },
      { icon: Search, label: t('navVerify'), path: '/verify' },
      { icon: History, label: t('navHistory'), path: '/history' },
    ] },
    { title: 'INVESTIGATION TOOLS', items: [
      { icon: Dna, label: 'Claim DNA Lab', path: '/claim-dna' },
      { icon: Network, label: 'Evidence intelligence', path: '/evidence-graph' },
      { icon: Scale, label: 'Evidence reasoning', path: '/evidence-reasoning' },
      { icon: Route, label: 'Source provenance', path: '/source-provenance' },
      { icon: Activity, label: 'Narrative evolution', path: '/narrative-evolution' },
      { icon: BellRing, label: 'Risk alerts & replay', path: '/risk-alerts' },
      { icon: ScanSearch, label: 'Media forensics', path: '/media-forensics' },
      { icon: Link2, label: t('navUrlInvestigation'), path: '/url-investigation' },
    ] },
  ];
  return <>
    <div className="workspace-mobile-bar"><Link className="brand" to="/"><Fingerprint /> OriginX</Link><button aria-label="Toggle workspace navigation" aria-expanded={open} aria-controls="workspace-sidebar" onClick={() => setOpen(!open)}>{open ? <X /> : <Menu />}</button></div>
    {open && <button className="sidebar-overlay" aria-label="Close navigation" onClick={() => setOpen(false)} />}
    <aside id="workspace-sidebar" className={`workspace-sidebar ${open ? 'is-open' : ''}`}>
      <Link className="brand sidebar-brand" to="/"><span className="brand-mark"><Fingerprint size={25} /></span>Origin<span className="brand-x">X</span></Link>
      <div className="workspace-label">YOUR CLARITY WORKSPACE</div>
      <nav aria-label="Workspace">{groups.map(group => <div className="nav-group" key={group.title}><p>{group.title}</p>{group.items.map(item => <Link key={item.path} to={item.path} aria-current={pathname === item.path ? 'page' : undefined} className={`workspace-nav-link ${pathname === item.path ? 'active' : ''}`}><item.icon size={18} /><span>{item.label}</span>{pathname === item.path && <span className="nav-active-dot" />}</Link>)}</div>)}</nav>
      <div className="sidebar-bottom"><Link to="/settings" className={`workspace-nav-link ${pathname === '/settings' ? 'active' : ''}`} aria-current={pathname === '/settings' ? 'page' : undefined}><Settings size={18} />{t('navSettings')}</Link></div>
    </aside>
  </>;
}
