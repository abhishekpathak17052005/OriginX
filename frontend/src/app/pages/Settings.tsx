import { Globe, Sun, Check } from 'lucide-react';
import { Sidebar } from '../components/Sidebar';
import { useLanguage } from '../components/LanguageContext';
import { SUPPORTED_LANGUAGES } from '../i18n/config';

export function Settings() {
  const { language, setLanguage, t } = useLanguage();
  return <div className="min-h-screen bg-[#F8FAFC]"><Sidebar /><main className="ml-64 p-8"><div className="max-w-3xl mx-auto">
    <span className="eyebrow">MAKE YOURSELF AT HOME</span><h1 className="text-3xl font-bold mt-3 mb-2">{t('settingsTitle')}</h1><p className="text-slate-500 mb-8">Personalize your workspace for a clearer reading experience.</p>
    <section className="settings-card"><div className="settings-icon"><Sun size={22} /></div><h2>{t('appearanceTitle')}</h2><p>A fresh perspective, in light.</p><div className="theme-preview"><div className="preview-sidebar" /><div className="preview-main"><span /><span /><div><i /><i /><i /></div></div></div><div className="theme-caption"><span>OriginX Light</span><span><Check size={16} /> Always on</span></div></section>
    <section className="settings-card"><div className="settings-icon"><Globe size={22} /></div><h2>{t('languageTitle')}</h2><p>{t('languageHint')}</p><label htmlFor="workspace-language" className="block mt-6 mb-2 text-sm">{t('languageLabel')}</label><select id="workspace-language" value={language} onChange={event => setLanguage(event.target.value as typeof language)} className="w-full rounded-xl border border-slate-200 bg-white p-3">{SUPPORTED_LANGUAGES.map(option => <option key={option.value} value={option.value}>{t(`languageName_${option.value}`)}</option>)}</select></section>
  </div></main></div>;
}
