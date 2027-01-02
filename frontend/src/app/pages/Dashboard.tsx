import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { motion } from 'motion/react';
import { TrendingUp, TrendingDown, CheckCircle2, XCircle, AlertCircle, Activity, Globe, ArrowRight, RefreshCw, Calendar, ChevronRight, Layers } from 'lucide-react';
import { Sidebar } from '../components/Sidebar';
import { useLanguage } from '../components/LanguageContext';
import { getDashboardSummary, type DashboardSummaryResponse } from '../services/api';
export function Dashboard() {
  const navigate = useNavigate();
  const {
    t,
    locale
  } = useLanguage();
  const [dashboardData, setDashboardData] = useState<DashboardSummaryResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastRefresh, setLastRefresh] = useState<Date | null>(null);
  const [hoveredStatIndex, setHoveredStatIndex] = useState<number | null>(null);
  const stats = useMemo(() => {
    const totals = dashboardData?.totals;
    const changes = dashboardData?.changes;
    return [{
      label: t('totalVerifications'),
      value: String(totals?.total_verifications ?? 0),
      change: changes?.total_verifications ?? '+0.0%',
      trend: (changes?.total_verifications || '+0.0%').startsWith('-') ? 'down' : 'up',
      icon: Activity,
      color: '#2563EB'
    }, {
      label: t('dashboardStatTrueClaims'),
      value: String(totals?.true_claims ?? 0),
      change: changes?.true_claims ?? '+0.0%',
      trend: (changes?.true_claims || '+0.0%').startsWith('-') ? 'down' : 'up',
      icon: CheckCircle2,
      color: '#22C55E'
    }, {
      label: t('dashboardStatFalseClaims'),
      value: String(totals?.false_claims ?? 0),
      change: changes?.false_claims ?? '+0.0%',
      trend: (changes?.false_claims || '+0.0%').startsWith('-') ? 'down' : 'up',
      icon: XCircle,
      color: '#EF4444'
    }, {
      label: t('dashboardStatUncertain'),
      value: String(totals?.uncertain_claims ?? 0),
      change: changes?.uncertain_claims ?? '+0.0%',
      trend: (changes?.uncertain_claims || '+0.0%').startsWith('-') ? 'down' : 'up',
      icon: AlertCircle,
      color: '#FBBF24'
    }] as const;
  }, [dashboardData, t]);
  const recentVerifications = dashboardData?.recent_verifications ?? [];
  const trendingTopics = dashboardData?.trending_topics ?? [];
  const formatDate = (value: string) => {
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) {
      return t('commonUnknownDate');
    }
    return parsed.toLocaleDateString(locale, {
      year: 'numeric',
      month: 'long',
      day: 'numeric'
    });
  };
  const fetchDashboard = async () => {
    setIsLoading(true);
    setError(null);
    try {
      const response = await getDashboardSummary({
        limit: 500
      });
      setDashboardData(response);
      setLastRefresh(new Date());
    } catch (fetchError) {
      setError(fetchError instanceof Error ? fetchError.message : t('dashboardLoadError'));
    } finally {
      setIsLoading(false);
    }
  };
  useEffect(() => {
    void fetchDashboard();
    const pollingIntervalSeconds = dashboardData?.refresh_interval_seconds ?? 30;
    const intervalId = window.setInterval(() => {
      void fetchDashboard();
    }, pollingIntervalSeconds * 1000);
    return () => window.clearInterval(intervalId);
  }, [dashboardData?.refresh_interval_seconds]);
  const getScoreColor = (score: number | null) => {
    if (score == null) return '#94A3B8';
    if (score >= 70) return '#22C55E';
    if (score >= 40) return '#FBBF24';
    return '#EF4444';
  };
  const getTopicLabel = (topicName: string): string => {
    const topicMap: Record<string, string> = {
      'Politics': 'topicPolitics',
      'Technology': 'topicTechnology',
      'Science': 'topicScience',
      'Health': 'topicHealth',
      'Security': 'topicSecurity',
      'Business': 'topicBusiness',
      'Entertainment': 'topicEntertainment',
      'Sports': 'topicSports',
      'Economy': 'topicEconomy'
    };
    const key = topicMap[topicName];
    return key ? t(key) : topicName;
  };
  const getVerificationStatusLabel = (status: string): string => {
    const normalized = (status || '').toLowerCase().trim();
    if (normalized.includes('false')) return t('historyStatusLikelyFalse');
    if (normalized.includes('true')) return t('historyStatusLikelyTrue');
    if (normalized.includes('uncertain')) return t('historyStatusUncertain');
    return status;
  };
  const getVerificationVisual = (status: string, score: number | null) => {
    const normalized = (status || '').toLowerCase().trim();
    if (normalized.includes('true') || (score != null && score >= 70 && !normalized.includes('false') && !normalized.includes('uncertain'))) {
      return {
        color: '#15803D',
        bg: '#F0FDF4',
        border: '#BBF7D0',
        bar: '#16A34A',
        Icon: CheckCircle2,
      };
    }
    if (normalized.includes('false') || (score != null && score < 40 && !normalized.includes('uncertain'))) {
      return {
        color: '#B91C1C',
        bg: '#FEF2F2',
        border: '#FECACA',
        bar: '#DC2626',
        Icon: XCircle,
      };
    }
    return {
      color: '#B45309',
      bg: '#FFFBEB',
      border: '#FDE68A',
      bar: '#D97706',
      Icon: AlertCircle,
    };
  };
  return <div className={`min-h-screen transition-all duration-300 ${'bg-[#F8FAFC]'}`}>
      <Sidebar />

      <div className="ml-64 p-8">
        <div className="max-w-7xl mx-auto">
          <div className="mb-8">
            <h1 className={`text-3xl font-bold mb-2 transition-colors flex items-center gap-3 ${'text-[#0F172A]'}`}>
              <span className={`inline-flex h-10 w-10 items-center justify-center rounded-xl ${'bg-[#EFF6FF] text-[#1D4ED8]'}`}>
                <Activity className="w-5 h-5" />
              </span>
              {t('dashboardTitle')}
            </h1>
            <p className={`transition-colors ${'text-[#64748B]'}`}>{t('dashboardSubtitle')}</p>
            <p className={`text-sm mt-1 ${'text-[#94A3B8]'}`}>
              {t('dashboardLiveSync', {
              seconds: dashboardData?.refresh_interval_seconds ?? 30
            })}
              {lastRefresh ? ` | ${t('dashboardLastRefresh', {
              time: lastRefresh.toLocaleTimeString()
            })}` : ''}
            </p>
          </div>

          <Link to="/investigation-brief" className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-blue-200 bg-blue-50 p-4 text-blue-900"><div><strong className="text-sm">Build an investigation brief</strong><p className="mt-1 text-xs text-slate-600">Run the offline fictional demo or audit your own evidence in one workflow.</p></div><span className="inline-flex items-center gap-2 text-sm font-medium">Open investigation <ArrowRight size={17}/></span></Link>

          {error && <div className="ox-error-banner mb-6" role="alert">
              <span>{error}</span>
              <button type="button" className="ox-retry-btn" onClick={() => void fetchDashboard()}>
                <RefreshCw className="w-3.5 h-3.5" /> Retry
              </button>
            </div>}

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
            {isLoading && !dashboardData ? Array.from({ length: 4 }, (_, i) => (
              <div key={`dash-sk-${i}`} className="rounded-2xl border border-[#E2E8F0] bg-white p-6">
                <div className="flex items-start justify-between mb-4">
                  <div className="w-12 h-12 rounded-xl ox-skeleton" />
                  <div className="w-14 h-5 rounded-full ox-skeleton" />
                </div>
                <div className="h-8 w-20 rounded-lg ox-skeleton mb-2" />
                <div className="h-4 w-32 rounded ox-skeleton" />
              </div>
            )) : stats.map((stat, index) => {
            const Icon = stat.icon;
            const isHovered = hoveredStatIndex === index;
            return <motion.div key={index} initial={{
              opacity: 0,
              y: 20
            }} animate={{
              opacity: 1,
              y: 0
            }} transition={{
              delay: index * 0.1
            }} onMouseEnter={() => setHoveredStatIndex(index)} onMouseLeave={() => setHoveredStatIndex(null)} className={`rounded-2xl border p-6 transition-all duration-300 hover:-translate-y-0.5 cursor-pointer relative overflow-hidden group ${'bg-white border-[#E2E8F0] shadow-sm'}`} style={isHovered ? {
              borderColor: `${stat.color}CC`,
              boxShadow: `0 16px 36px ${stat.color}26`
            } : undefined}>
                  <div className="absolute inset-0 rounded-2xl border border-white/0 bg-white/0 transition-all duration-300 pointer-events-none" style={isHovered ? {
                borderColor: `${stat.color}C0`,
                backgroundColor: `${stat.color}0F`
              } : undefined} />

                  <div className="relative z-10">
                    <div className="flex items-start justify-between mb-4">
                      <div className={`w-12 h-12 rounded-xl flex items-center justify-center transition-all ${''}`} style={{
                    backgroundColor: `${stat.color}15`,
                    boxShadow: 'none'
                  }}>
                        <Icon className="w-6 h-6" style={{
                      color: stat.color
                    }} />
                      </div>
                      <div className={`flex items-center gap-1 text-sm font-medium ${stat.trend === 'up' ? 'text-[#22C55E]' : 'text-[#EF4444]'}`}>
                        {stat.trend === 'up' ? <TrendingUp className="w-4 h-4" /> : <TrendingDown className="w-4 h-4" />}
                        <span>{stat.change}</span>
                      </div>
                    </div>

                    <p className={`text-3xl font-bold mb-1 tabular-nums transition-colors ${'text-[#0F172A]'}`} style={isHovered ? {
                  color: stat.color
                } : undefined}>
                      {stat.value}
                    </p>
                    <p className={`text-sm transition-colors ${'text-[#64748B]'}`}>{stat.label}</p>
                  </div>
                </motion.div>;
          })}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="lg:col-span-2">
              <div className={`rounded-2xl border p-6 transition-all duration-300 ${'bg-white border-[#E2E8F0] shadow-sm'}`}>
                <div className="flex items-center justify-between mb-6">
                  <h2 className={`text-xl font-bold transition-colors flex items-center gap-2 ${'text-[#0F172A]'}`}>
                    <span className={`inline-flex h-8 w-8 items-center justify-center rounded-lg ${'bg-[#EFF6FF] text-[#1D4ED8]'}`}>
                      <CheckCircle2 className="w-4 h-4" />
                    </span>
                    {t('dashboardRecentVerifications')}
                  </h2>
                  <Link to="/history" className="text-sm text-[#2563EB] hover:text-[#1D4ED8] flex items-center gap-1 font-medium transition-colors">
                    {t('dashboardViewAll')}
                    <ArrowRight className="w-4 h-4" />
                  </Link>
                </div>

                <div className="space-y-2.5">
                  {recentVerifications.map((verification, index) => {
                  const visual = getVerificationVisual(verification.status, verification.score);
                  const StatusIcon = visual.Icon;
                  const statusLabel = getVerificationStatusLabel(verification.status);
                  return <motion.button type="button" key={verification.id} onClick={() => navigate('/verify', {
                    state: { claimText: verification.claim, source: 'dashboard' }
                  })} initial={{
                    opacity: 0,
                    y: 8
                  }} animate={{
                    opacity: 1,
                    y: 0
                  }} transition={{
                    delay: Math.min(index * 0.05, 0.3)
                  }} className="w-full text-left flex items-center gap-3.5 rounded-xl border border-[#E2E8F0] bg-white px-4 py-3.5 transition-all duration-200 hover:border-[#BFDBFE] hover:bg-[#F8FAFC] hover:shadow-sm group relative overflow-hidden">
                        <span className="absolute left-0 top-2.5 bottom-2.5 w-1 rounded-r-full transition-opacity" style={{ backgroundColor: visual.bar }} />
                        <span className="ml-1 flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg border" style={{
                          backgroundColor: visual.bg,
                          borderColor: visual.border,
                          color: visual.color,
                        }}>
                          <StatusIcon className="w-4 h-4" />
                        </span>
                        <div className="flex-1 min-w-0">
                          <p className="font-medium text-[#0F172A] truncate group-hover:text-[#2563EB] transition-colors">
                            {verification.claim}
                          </p>
                          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[#64748B]">
                            <span className="inline-flex items-center gap-1">
                              <Calendar className="w-3 h-3 text-[#94A3B8]" />
                              {formatDate(verification.created_at)}
                            </span>
                            <span className="inline-flex items-center gap-1 tabular-nums">
                              <Layers className="w-3 h-3 text-[#94A3B8]" />
                              {t('commonSourcesCount', { count: verification.sources })}
                            </span>
                          </div>
                        </div>
                        <div className="flex items-center gap-2.5 flex-shrink-0">
                          {verification.score != null ? (
                            <div className="flex flex-col items-end">
                              <span className="inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold tabular-nums" style={{
                                backgroundColor: visual.bg,
                                borderColor: visual.border,
                                color: visual.color,
                              }}>
                                {verification.score}% · {statusLabel}
                              </span>
                            </div>
                          ) : (
                            <span className="inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-semibold" style={{
                              backgroundColor: visual.bg,
                              borderColor: visual.border,
                              color: visual.color,
                            }}>
                              {statusLabel}
                            </span>
                          )}
                          <ChevronRight className="w-4 h-4 text-[#CBD5E1] transition-transform group-hover:translate-x-0.5 group-hover:text-[#2563EB]" />
                        </div>
                      </motion.button>;
                })}

                  {isLoading && !dashboardData && Array.from({ length: 3 }, (_, i) => (
                    <div key={`recent-sk-${i}`} className="border border-[#E2E8F0] rounded-xl p-4">
                      <div className="flex items-start justify-between gap-4 mb-3">
                        <div className="flex-1 space-y-2">
                          <div className="h-4 w-5/6 rounded ox-skeleton" />
                          <div className="h-4 w-3/5 rounded ox-skeleton" />
                        </div>
                        <div className="w-12 h-12 rounded-full ox-skeleton" />
                      </div>
                      <div className="h-3 w-48 rounded ox-skeleton" />
                    </div>
                  ))}

                  {!recentVerifications.length && !isLoading && <div className="ox-empty-state">
                      <p className="text-sm mb-3">{t('dashboardNoHistory')}</p>
                      <Link to="/verify" className="primary-button">Investigate a claim <ArrowRight size={15} /></Link>
                    </div>}
                </div>
              </div>
            </div>

            <div className="lg:col-span-1">
              <div className={`rounded-2xl border p-6 mb-6 transition-all duration-300 ${'bg-white border-[#E2E8F0] shadow-sm'}`}>
                <div className="flex items-center justify-between mb-6">
                  <h2 className={`text-xl font-bold transition-colors flex items-center gap-2 ${'text-[#0F172A]'}`}>
                    <span className={`inline-flex h-8 w-8 items-center justify-center rounded-lg ${'bg-[#EFF6FF] text-[#1D4ED8]'}`}>
                      <TrendingUp className="w-4 h-4" />
                    </span>
                    {t('dashboardTrendingTopics')}
                  </h2>
                  <div className="inline-flex items-center gap-2 rounded-full border border-[#EF4444]/20 bg-[#EF4444]/10 px-3 py-1.5">
                    <span className="relative flex h-2.5 w-2.5">
                      <span className="absolute inline-flex h-full w-full animate-[ping_1.4s_cubic-bezier(0,0,0.2,1)_infinite] rounded-full bg-[#EF4444] opacity-70"></span>
                      <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-[#EF4444] animate-[pulse_1.4s_ease-in-out_infinite] shadow-[0_0_10px_rgba(239,68,68,0.8)]"></span>
                    </span>
                    <span className="text-sm font-medium text-[#EF4444] animate-[pulse_1.4s_ease-in-out_infinite]">LIVE</span>
                  </div>
                </div>

                <div className="space-y-4">
                  {trendingTopics.map((topic, index) => <motion.div key={index} initial={{
                  opacity: 0,
                  x: 20
                }} animate={{
                  opacity: 1,
                  x: 0
                }} transition={{
                  delay: index * 0.1
                }} className="flex items-center justify-between group cursor-pointer">
                      <div className="flex items-center gap-3">
                        <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${topic.trend === 'up' ? 'bg-[#22C55E]/10' : 'bg-[#EF4444]/10'}`}>
                          {topic.trend === 'up' ? <TrendingUp className="w-4 h-4 text-[#22C55E]" /> : <TrendingDown className="w-4 h-4 text-[#EF4444]" />}
                        </div>
                        <span className={`transition-colors group-hover:text-[#2563EB] ${'text-[#0F172A]'}`}>{getTopicLabel(topic.topic)}</span>
                      </div>
                      <span className={`text-sm font-medium transition-colors ${'text-[#64748B]'}`}>{topic.count}</span>
                    </motion.div>)}

                  {!trendingTopics.length && !isLoading && <div className={`rounded-xl border px-4 py-5 text-sm ${'border-[#E2E8F0] bg-[#F8FAFC] text-[#64748B]'}`}>
                      {t('dashboardNoTrendingTopics')}
                    </div>}
                </div>
              </div>
            </div>
          </div>

          <div className="mt-8">
            <div className={`rounded-2xl p-8 border transition-all duration-300 ${'bg-gradient-to-br from-[#F8FAFC] to-white border-[#E2E8F0]'}`}>
              <h2 className={`text-xl font-bold mb-6 transition-colors ${'text-[#0F172A]'}`}>{t('dashboardQuickActions')}</h2>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <Link to="/verify" className={`p-6 border rounded-xl transition-all duration-300 hover:shadow-2xl group relative overflow-hidden ${'bg-white border-[#E2E8F0] hover:border-[#2563EB] hover:shadow-md'}`}>

                  <div className="relative z-10">
                    <div className="w-10 h-10 bg-gradient-to-br from-[#2563EB] to-[#3B82F6] rounded-lg flex items-center justify-center mb-4 shadow-lg shadow-[#2563EB]/30">
                      <CheckCircle2 className="w-5 h-5 text-white" />
                    </div>
                    <h3 className={`mb-2 font-semibold group-hover:text-[#2563EB] transition-colors ${'text-[#0F172A]'}`}>{t('dashboardActionVerifyTitle')}</h3>
                    <p className={`text-sm transition-colors ${'text-[#64748B]'}`}>{t('dashboardActionVerifyDesc')}</p>
                  </div>
                </Link>

                <Link to="/history" className={`p-6 border rounded-xl transition-all duration-300 hover:shadow-2xl group relative overflow-hidden ${'bg-white border-[#E2E8F0] hover:border-[#2563EB] hover:shadow-md'}`}>

                  <div className="relative z-10">
                    <div className="w-10 h-10 bg-gradient-to-br from-[#2563EB] to-[#3B82F6] rounded-lg flex items-center justify-center mb-4 shadow-lg shadow-[#2563EB]/30">
                      <Activity className="w-5 h-5 text-white" />
                    </div>
                    <h3 className={`mb-2 font-semibold group-hover:text-[#2563EB] transition-colors ${'text-[#0F172A]'}`}>{t('dashboardActionHistoryTitle')}</h3>
                    <p className={`text-sm transition-colors ${'text-[#64748B]'}`}>{t('dashboardActionHistoryDesc')}</p>
                  </div>
                </Link>

                <Link to="/settings" className={`p-6 border rounded-xl transition-all duration-300 hover:shadow-2xl group relative overflow-hidden ${'bg-white border-[#E2E8F0] hover:border-[#2563EB] hover:shadow-md'}`}>

                  <div className="relative z-10">
                    <div className="w-10 h-10 bg-gradient-to-br from-[#2563EB] to-[#3B82F6] rounded-lg flex items-center justify-center mb-4 shadow-lg shadow-[#2563EB]/30">
                      <Globe className="w-5 h-5 text-white" />
                    </div>
                    <h3 className={`mb-2 font-semibold group-hover:text-[#2563EB] transition-colors ${'text-[#0F172A]'}`}>{t('dashboardActionSettingsTitle')}</h3>
                    <p className={`text-sm transition-colors ${'text-[#64748B]'}`}>{t('dashboardActionSettingsDesc')}</p>
                  </div>
                </Link>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>;
}
