import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { AnimatePresence, motion } from 'motion/react';
import { Search, Filter, Download, ExternalLink, Calendar, Database, ChevronDown, Check, RefreshCw, ChevronLeft, ChevronRight, ArrowRight } from 'lucide-react';
import { Sidebar } from '../components/Sidebar';
import { useLanguage } from '../components/LanguageContext';
import { getHistoryVerifications, type HistoryVerificationItem } from '../services/api';
interface HistoryItem {
  id: string;
  claim: string;
  credibilityScore: number | null;
  createdAt: string;
  sourcesFound: number;
  status: 'likelyTrue' | 'likelyFalse' | 'uncertain';
}
export function History() {
  const navigate = useNavigate();
  const {
    t,
    locale
  } = useLanguage();
  const [searchQuery, setSearchQuery] = useState('');
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [sortBy, setSortBy] = useState<string>('date');
  const [currentPage, setCurrentPage] = useState(1);
  const [isStatusDropdownOpen, setIsStatusDropdownOpen] = useState(false);
  const [historyData, setHistoryData] = useState<HistoryItem[]>([]);
  const [refreshIntervalSeconds, setRefreshIntervalSeconds] = useState(30);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const statusDropdownRef = useRef<HTMLDivElement>(null);
  const statusOptions = [{
    value: 'all',
    label: t('historyFilterAllStatus')
  }, {
    value: 'likelyTrue',
    label: t('historyStatusLikelyTrue')
  }, {
    value: 'uncertain',
    label: t('historyStatusUncertain')
  }, {
    value: 'likelyFalse',
    label: t('historyStatusLikelyFalse')
  }];
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (!statusDropdownRef.current?.contains(event.target as Node)) {
        setIsStatusDropdownOpen(false);
      }
    };
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setIsStatusDropdownOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleEscape);
    };
  }, []);
  const normalizeStatus = (item: HistoryVerificationItem, score: number | null): HistoryItem['status'] => {
    const verdict = (item.verdict || '').toLowerCase().trim();
    if (verdict === 'contradicted by available evidence') return 'likelyFalse';
    if (verdict === 'supported by available evidence') return 'likelyTrue';
    return 'uncertain';
  };
  const getStatusLabel = (status: HistoryItem['status']): string => {
    if (status === 'likelyTrue') return t('historyStatusLikelyTrue');
    if (status === 'likelyFalse') return t('historyStatusLikelyFalse');
    return t('historyStatusUncertain');
  };
  const formatDisplayDate = (isoDate: string): string => {
    const parsed = new Date(isoDate);
    if (Number.isNaN(parsed.getTime())) return t('commonUnknownDate');
    return parsed.toLocaleDateString(locale, {
      year: 'numeric',
      month: 'long',
      day: 'numeric'
    });
  };
  const loadHistory = async () => {
    setIsLoadingHistory(true);
    setHistoryError(null);
    try {
      const response = await getHistoryVerifications({
        limit: 500
      });
      const mapped: HistoryItem[] = response.items.map(item => {
        const score = typeof item.credibility_score === "number" && Number.isFinite(item.credibility_score) ? Math.round(item.credibility_score) : null;
        return {
          id: item.id,
          claim: item.claim_text,
          credibilityScore: score,
          createdAt: item.created_at,
          sourcesFound: item.sources_count,
          status: normalizeStatus(item, score)
        };
      });
      setHistoryData(mapped);
      setRefreshIntervalSeconds(response.refresh_interval_seconds || 30);
    } catch (error) {
      setHistoryError(error instanceof Error ? error.message : t('historyLoadError'));
    } finally {
      setIsLoadingHistory(false);
    }
  };
  useEffect(() => {
    void loadHistory();
    const intervalId = window.setInterval(() => {
      void loadHistory();
    }, Math.max(5, refreshIntervalSeconds) * 1000);
    return () => window.clearInterval(intervalId);
  }, [refreshIntervalSeconds]);
  const getScoreColor = (score: number | null) => {
    if (score == null) return '#94A3B8';
    if (score >= 70) return '#22C55E';
    if (score >= 40) return '#FBBF24';
    return '#EF4444';
  };
  const getStatusColor = (status: HistoryItem['status']) => {
    if (status === 'likelyTrue') return '#22C55E';
    if (status === 'likelyFalse') return '#EF4444';
    return '#FBBF24';
  };
  const getScoreStyles = (score: number | null) => {
    const color = getScoreColor(score);
    return {
      text: color,
      border: `${color}33`,
      shadow: `0 0 0 1px ${color}22, 0 8px 20px ${color}12`
    };
  };
  const getStatusStyles = (status: HistoryItem['status']) => {
    const color = getStatusColor(status);
    return {
      text: color,
      border: `${color}3D`,
      shadow: `0 0 16px ${color}12`
    };
  };
  const selectedStatusLabel = statusOptions.find(option => option.value === filterStatus)?.label || t('historyFilterAllStatus');
  const itemsPerPage = 8;
  const filteredData = historyData.filter(item => {
    const matchesSearch = item.claim.toLowerCase().includes(searchQuery.toLowerCase());
    const matchesFilter = filterStatus === 'all' || item.status === filterStatus;
    return matchesSearch && matchesFilter;
  }).sort((a, b) => {
    if (sortBy === 'score') return (b.credibilityScore ?? -1) - (a.credibilityScore ?? -1);
    return new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime();
  });
  const totalPages = Math.max(1, Math.ceil(filteredData.length / itemsPerPage));
  const startIndex = (currentPage - 1) * itemsPerPage;
  const paginatedData = filteredData.slice(startIndex, startIndex + itemsPerPage);
  useEffect(() => {
    setCurrentPage(1);
  }, [searchQuery, filterStatus, sortBy]);
  useEffect(() => {
    if (currentPage > totalPages) {
      setCurrentPage(totalPages);
    }
  }, [currentPage, totalPages]);
  const trueCount = historyData.filter(item => item.status === 'likelyTrue').length;
  const falseCount = historyData.filter(item => item.status === 'likelyFalse').length;
  const uncertainCount = historyData.filter(item => item.status === 'uncertain').length;
  const accuracyRate = historyData.length ? `${(trueCount / historyData.length * 100).toFixed(1)}%` : '0.0%';
  const escapeCsvCell = (value: string | number | null) => {
    const str = value == null ? '' : String(value);
    const safe = /^[=+\-@\t\r]/.test(str) ? `'${str}` : str;
    return `"${safe.replace(/"/g, '""')}"`;
  };
  const exportFilteredCsv = () => {
    if (!filteredData.length) return;
    const header = ['Claim', 'Credibility Score', 'Status', 'Created At', 'Sources'].join(',');
    const rows = filteredData.map(item => [
      escapeCsvCell(item.claim),
      escapeCsvCell(item.credibilityScore),
      escapeCsvCell(getStatusLabel(item.status)),
      escapeCsvCell(item.createdAt),
      escapeCsvCell(item.sourcesFound),
    ].join(','));
    const blob = new Blob([[header, ...rows].join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `originx-history-${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };
  const isInitialHistoryLoad = isLoadingHistory && !historyData.length;
  return <div className={`min-h-screen transition-all duration-300 ${'bg-[#F8FAFC]'}`}>
      <Sidebar />

      <div className="ml-64 p-8">
        <div className="max-w-7xl mx-auto">
          <div className="mb-8">
            <h1 className={`text-3xl font-bold mb-2 transition-colors flex items-center gap-3 ${'text-[#0F172A]'}`}>
              <span className={`inline-flex h-10 w-10 items-center justify-center rounded-xl ${'bg-[#EFF6FF] text-[#1D4ED8]'}`}>
                <Database className="w-5 h-5" />
              </span>
              {t('historyTitle')}
            </h1>
            <p className={`transition-colors ${'text-[#64748B]'}`}>{t('historySubtitle')}</p>
            <p className={`text-sm mt-1 ${'text-[#94A3B8]'}`}>
              {t('historyLiveSync', {
              seconds: refreshIntervalSeconds
            })}
            </p>
            {isLoadingHistory && historyData.length > 0 && <div className="mt-3 inline-flex items-center gap-2 rounded-xl border border-[#3B82F6]/20 bg-[#3B82F6]/10 px-3 py-1.5">
                <div className="h-3.5 w-3.5 rounded-full border-2 border-[#3B82F6]/30 border-t-[#3B82F6] animate-spin" />
                <span className="text-xs text-[#3B82F6]">{t('historyLoading')}</span>
              </div>}
          </div>

          {historyError && <div className="ox-error-banner mb-6" role="alert">
              <span>{historyError}</span>
              <button type="button" className="ox-retry-btn" onClick={() => void loadHistory()}>
                <RefreshCw className="w-3.5 h-3.5" /> Retry
              </button>
            </div>}

          {isInitialHistoryLoad && <motion.div initial={{
          opacity: 0,
          y: 20
        }} animate={{
          opacity: 1,
          y: 0
        }} className={`rounded-[28px] border p-8 shadow-sm transition-colors ${'bg-white border-[#E2E8F0]'}`}>
              <div className="flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
                <div>
                  <p className={`text-xs uppercase tracking-[0.18em] mb-2 ${'text-[#94A3B8]'}`}>{t('historyTitle')}</p>
                  <h2 className={`text-2xl mb-3 ${'text-[#0F172A]'}`}>{t('historyLoading')}</h2>
                  <p className={'text-[#64748B]'}>{t('historySubtitle')}</p>
                </div>

                <div className="flex items-center gap-3 rounded-2xl border border-[#3B82F6]/20 bg-[#3B82F6]/10 px-5 py-4">
                  <div className="h-10 w-10 rounded-full border-2 border-[#3B82F6]/30 border-t-[#3B82F6] animate-spin" />
                  <div>
                    <p className="text-sm text-[#3B82F6]">{t('historyLiveSync', {
                    seconds: refreshIntervalSeconds
                  })}</p>
                    <p className={`text-xs ${'text-[#64748B]'}`}>{t('historyLoading')}</p>
                  </div>
                </div>
              </div>

              <div className="mt-8 grid grid-cols-1 md:grid-cols-3 gap-4">
                {[1, 2, 3].map(index => <div key={index} className={`rounded-2xl border p-5 animate-pulse ${'bg-[#F8FAFC] border-[#E2E8F0]'}`}>
                    <div className={`h-3 w-28 rounded-full mb-4 ${'bg-slate-200'}`} />
                    <div className={`h-8 w-20 rounded-full mb-4 ${'bg-slate-200'}`} />
                    <div className={`h-3 w-full rounded-full mb-2 ${'bg-slate-200'}`} />
                    <div className={`h-3 w-4/5 rounded-full ${'bg-slate-200'}`} />
                  </div>)}
              </div>
            </motion.div>}

          {!isInitialHistoryLoad && <>

          <div className={`rounded-2xl border p-6 mb-6 transition-all duration-300 ${'bg-white border-[#E2E8F0] shadow-sm hover:shadow-md'}`}>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className="md:col-span-2">
                <div className="relative">
                  <Search className="absolute left-4 top-1/2 -translate-y-1/2 w-5 h-5 text-[#94A3B8]" />
                  <input type="text" value={searchQuery} onChange={e => setSearchQuery(e.target.value)} placeholder={t('historySearchPlaceholder')} className={`w-full pl-12 pr-4 py-3 border rounded-xl outline-none focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/20 transition-all ${'bg-[#F8FAFC] border-[#E2E8F0] text-[#0F172A] placeholder:text-[#94A3B8]'}`} />
                </div>
              </div>

              <div className="flex gap-2">
                <div className="flex-1 relative" ref={statusDropdownRef}>
                  <button type="button" onClick={() => setIsStatusDropdownOpen(prev => !prev)} className={`w-full pl-10 pr-10 py-3 border rounded-xl outline-none focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/20 transition-all text-left flex items-center ${'bg-[#F8FAFC] border-[#E2E8F0] text-[#0F172A] hover:border-[#2563EB]/40'}`} aria-expanded={isStatusDropdownOpen} aria-haspopup="listbox">
                    <Filter className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[#94A3B8]" />
                    <span>{selectedStatusLabel}</span>
                    <ChevronDown className={`absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[#94A3B8] transition-transform duration-200 ${isStatusDropdownOpen ? 'rotate-180' : 'rotate-0'}`} />
                  </button>

                  <AnimatePresence>
                    {isStatusDropdownOpen && <motion.div initial={{
                      opacity: 0,
                      scale: 0.92,
                      y: -8
                    }} animate={{
                      opacity: 1,
                      scale: 1,
                      y: 0
                    }} exit={{
                      opacity: 0,
                      scale: 0.92,
                      y: -6
                    }} transition={{
                      duration: 0.18,
                      ease: 'easeOut'
                    }} className={`absolute top-full mt-2 left-0 w-full rounded-xl border shadow-2xl overflow-hidden z-30 origin-top ${'bg-white border-[#E2E8F0] shadow-black/10'}`} role="listbox">
                        <div className="py-1">
                          {statusOptions.map(option => {
                          const isSelected = filterStatus === option.value;
                          return <button key={option.value} type="button" onClick={() => {
                            setFilterStatus(option.value);
                            setIsStatusDropdownOpen(false);
                          }} className={`w-full px-3 py-2.5 text-left text-sm flex items-center justify-between transition-colors ${'text-[#0F172A] hover:bg-[#F8FAFC]'} ${isSelected ? 'bg-[#EFF6FF]' : ''}`} role="option" aria-selected={isSelected}>
                                <span>{option.label}</span>
                                {isSelected && <Check className="w-4 h-4 text-[#2563EB]" />}
                              </button>;
                        })}
                        </div>
                      </motion.div>}
                  </AnimatePresence>
                </div>

                <button type="button" onClick={exportFilteredCsv} disabled={!filteredData.length} title={t('historyExportTitle')} aria-label="Export filtered history as CSV" className="px-4 py-3 bg-[#2563EB] text-white rounded-xl hover:bg-[#1D4ED8] transition-all disabled:opacity-50 disabled:cursor-not-allowed">
                  <Download className="w-5 h-5" />
                </button>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">
            <div className={`rounded-xl border p-4 transition-all duration-300 hover:-translate-y-0.5 ${'bg-white border-[#E2E8F0] hover:shadow-md hover:border-[#CBD5E1]'}`}>
              <p className={`text-sm mb-1 ${'text-[#64748B]'}`}>{t('totalVerifications')}</p>
              <p className={`text-2xl ${'text-[#0F172A]'}`}>{historyData.length}</p>
            </div>
            <div className={`rounded-xl border p-4 transition-all duration-300 hover:-translate-y-0.5 ${'bg-white border-[#E2E8F0] hover:shadow-md hover:border-[#CBD5E1]'}`}>
              <p className={`text-sm mb-1 ${'text-[#64748B]'}`}>{t('historyStatusLikelyTrue')}</p>
              <p className="text-2xl text-[#22C55E]">{trueCount}</p>
            </div>
            <div className={`rounded-xl border p-4 transition-all duration-300 hover:-translate-y-0.5 ${'bg-white border-[#E2E8F0] hover:shadow-md hover:border-[#CBD5E1]'}`}>
              <p className={`text-sm mb-1 ${'text-[#64748B]'}`}>{t('historyStatusLikelyFalse')}</p>
              <p className="text-2xl text-[#EF4444]">{falseCount}</p>
            </div>
            <div className={`rounded-xl border p-4 transition-all duration-300 hover:-translate-y-0.5 ${'bg-white border-[#E2E8F0] hover:shadow-md hover:border-[#CBD5E1]'}`}>
              <p className={`text-sm mb-1 ${'text-[#64748B]'}`}>{t('historyStatusUncertain')}</p>
              <p className="text-2xl text-[#FBBF24]">{uncertainCount}</p>
            </div>
          </div>

          <div className={`rounded-2xl border shadow-sm overflow-hidden transition-colors ${'bg-white border-[#E2E8F0]'}`}>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className={`border-b transition-colors ${'bg-[#F8FAFC] border-[#E2E8F0]'}`}>
                  <tr>
                    <th className={`text-left px-6 py-4 text-sm ${'text-[#64748B]'}`}>{t('historyHeaderClaim')}</th>
                    <th className={`text-left px-6 py-4 text-sm ${'text-[#64748B]'}`}>{t('historyHeaderCredibilityScore')}</th>
                    <th className={`text-left px-6 py-4 text-sm ${'text-[#64748B]'}`}>{t('historyHeaderStatus')}</th>
                    <th className={`text-left px-6 py-4 text-sm ${'text-[#64748B]'}`}>{t('historyHeaderDate')}</th>
                    <th className={`text-left px-6 py-4 text-sm ${'text-[#64748B]'}`}>{t('historyHeaderSources')}</th>
                    <th className={`text-left px-6 py-4 text-sm ${'text-[#64748B]'}`}>{t('historyHeaderAction')}</th>
                  </tr>
                </thead>
                <tbody>
                  {paginatedData.map((item, index) => <motion.tr key={item.id} initial={{
                    opacity: 0,
                    y: 20
                  }} animate={{
                    opacity: 1,
                    y: 0
                  }} transition={{
                    delay: index * 0.05
                  }} className={`border-b transition-colors ${'border-[#E2E8F0] hover:bg-[#F8FAFC]'}`}>
                      {(() => {
                      const scoreStyle = getScoreStyles(item.credibilityScore);
                      const statusStyle = getStatusStyles(item.status);
                      return <>
                            <td className="px-6 py-4">
                              <p className={`max-w-md ${'text-[#0F172A]'}`}>{item.claim}</p>
                            </td>
                            <td className="px-6 py-4">
                              <div className="flex flex-col gap-1.5 min-w-[110px]">
                                <span className="text-base font-semibold tabular-nums" style={{ color: scoreStyle.text }}>
                                  {item.credibilityScore === null ? "Unavailable" : `${item.credibilityScore}%`}
                                </span>
                                {item.credibilityScore !== null && (
                                  <div className="h-1.5 w-24 rounded-full bg-[#E2E8F0] overflow-hidden">
                                    <div className="h-full rounded-full transition-all" style={{ width: `${Math.min(100, Math.max(0, item.credibilityScore))}%`, backgroundColor: scoreStyle.text }} />
                                  </div>
                                )}
                              </div>
                            </td>
                            <td className="px-6 py-4">
                              <div className="inline-flex px-5 py-2 rounded-full text-sm border backdrop-blur-sm" style={{
                            background: 'transparent',
                            color: statusStyle.text,
                            borderColor: statusStyle.border,
                            boxShadow: statusStyle.shadow
                          }}>
                                {getStatusLabel(item.status)}
                              </div>
                            </td>
                            <td className="px-6 py-4">
                              <div className={`flex items-center gap-2 text-sm ${'text-[#64748B]'}`}>
                                <Calendar className="w-4 h-4" />
                                <span>{formatDisplayDate(item.createdAt)}</span>
                              </div>
                            </td>
                            <td className="px-6 py-4">
                              <span className={'text-[#64748B]'}>{item.sourcesFound}</span>
                            </td>
                            <td className="px-6 py-4">
                              <button onClick={() => navigate('/verify', {
                            state: {
                              claimText: item.claim,
                              source: 'history'
                            }
                          })} className="text-[#2563EB] hover:text-[#1D4ED8] flex items-center gap-1 text-sm transition-colors">
                                {t('historyActionView')}
                                <ExternalLink className="w-4 h-4" />
                              </button>
                            </td>
                          </>;
                    })()}
                    </motion.tr>)}
                </tbody>
              </table>
            </div>

            {filteredData.length === 0 && <div className="py-14 px-6 text-center">
                <div className="w-14 h-14 rounded-2xl flex items-center justify-center mx-auto mb-4 bg-[#EFF6FF] text-[#2563EB]">
                  <Search className="w-6 h-6" />
                </div>
                <p className="text-[#475569] text-sm mb-4">{t('historyNoResults')}</p>
                <button type="button" onClick={() => navigate('/verify')} className="primary-button">
                  Investigate a claim <ArrowRight className="w-4 h-4" />
                </button>
              </div>}
          </div>

          {filteredData.length > 0 && <div className="mt-6 flex flex-wrap items-center justify-between gap-4">
              <p className={`text-sm tabular-nums ${'text-[#64748B]'}`}>
                {t('historyShowingResults', {
                from: startIndex + 1,
                to: Math.min(startIndex + itemsPerPage, filteredData.length),
                total: filteredData.length
              })}
              </p>

              <div className="flex flex-wrap items-center gap-2">
                <button onClick={() => setCurrentPage(prev => Math.max(1, prev - 1))} disabled={currentPage === 1} className={`inline-flex items-center gap-1 px-3.5 py-2 border rounded-lg text-sm transition-colors ${currentPage === 1 ? 'border-[#E2E8F0] text-[#94A3B8] bg-[#F8FAFC] cursor-not-allowed' : 'border-[#E2E8F0] bg-white text-[#475569] hover:bg-[#EFF6FF] hover:border-[#BFDBFE]'}`}>
                  <ChevronLeft className="w-4 h-4" />
                  {t('historyPrevious')}
                </button>

                {Array.from({
                length: totalPages
              }, (_, index) => {
                const pageNumber = index + 1;
                const isActive = pageNumber === currentPage;
                return <button key={pageNumber} onClick={() => setCurrentPage(pageNumber)} className={`w-9 h-9 rounded-lg text-sm tabular-nums transition-colors ${isActive ? 'bg-[#2563EB] text-white hover:bg-[#1D4ED8]' : 'border border-[#E2E8F0] bg-white text-[#64748B] hover:bg-[#EFF6FF]'}`}>
                      {pageNumber}
                    </button>;
              })}

                <button onClick={() => setCurrentPage(prev => Math.min(totalPages, prev + 1))} disabled={currentPage === totalPages} className={`inline-flex items-center gap-1 px-3.5 py-2 border rounded-lg text-sm transition-colors ${currentPage === totalPages ? 'border-[#E2E8F0] text-[#94A3B8] bg-[#F8FAFC] cursor-not-allowed' : 'border-[#E2E8F0] bg-white text-[#475569] hover:bg-[#EFF6FF] hover:border-[#BFDBFE]'}`}>
                  {t('historyNext')}
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            </div>}

          <div className="mt-8 bg-gradient-to-br from-[#2563EB]/5 to-[#3B82F6]/5 border border-[#2563EB]/20 rounded-2xl p-8">
            <div className="flex items-start gap-4">
              <div className="w-12 h-12 bg-gradient-to-br from-[#2563EB] to-[#3B82F6] rounded-xl flex items-center justify-center flex-shrink-0">
                <Database className="w-6 h-6 text-white" />
              </div>
              <div className="flex-1">
                <h3 className={`text-lg mb-2 ${'text-[#0F172A]'}`}>{t('historyDatasetInfoTitle')}</h3>
                <p className={`mb-4 ${'text-[#64748B]'}`}>
                  {t('historyDatasetInfoDesc')} <strong className={'text-[#0F172A]'}>{t('historyDatasetInfoDescEm')}</strong>
                </p>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <div className={`rounded-xl p-4 transition-all duration-300 hover:-translate-y-0.5 ${'bg-white hover:shadow-md'}`}>
                    <p className={`text-sm mb-1 ${'text-[#64748B]'}`}>{t('totalVerifications')}</p>
                    <p className={`text-2xl ${'text-[#0F172A]'}`}>{historyData.length}</p>
                  </div>
                  <div className={`rounded-xl p-4 transition-all duration-300 hover:-translate-y-0.5 ${'bg-white hover:shadow-md'}`}>
                    <p className={`text-sm mb-1 ${'text-[#64748B]'}`}>{t('historyDatasetMisinfo')}</p>
                    <p className="text-2xl text-[#EF4444]">{falseCount}</p>
                  </div>
                  <div className={`rounded-xl p-4 transition-all duration-300 hover:-translate-y-0.5 ${'bg-white hover:shadow-md'}`}>
                    <p className={`text-sm mb-1 ${'text-[#64748B]'}`}>{t('historyDatasetAccuracy')}</p>
                    <p className="text-2xl text-[#22C55E]">{accuracyRate}</p>
                  </div>
                </div>
              </div>
            </div>
          </div>
            </>}
        </div>
      </div>
    </div>;
}
