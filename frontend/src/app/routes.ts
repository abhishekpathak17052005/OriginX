import { createBrowserRouter } from "react-router";
import { LandingPage } from "./pages/LandingPage";
import { SectionTransitionLayout } from "./components/SectionTransitionLayout";

export const router = createBrowserRouter([
  {
    path: "/",
    Component: LandingPage,
  },
  {
    Component: SectionTransitionLayout,
    children: [
      {
        path: "/dashboard",
        lazy: async () => ({ Component: (await import("./pages/Dashboard")).Dashboard }),
      },
      { path: "/investigation-brief", lazy: async () => ({ Component: (await import("./pages/InvestigationBrief")).InvestigationBrief }) },
      { path: "/investigation-agent", lazy: async () => ({ Component: (await import("./pages/InvestigationAgentLab")).InvestigationAgentLab }) },
      { path: "/investigations", lazy: async () => ({ Component: (await import("./pages/InvestigationWorkspace")).InvestigationWorkspace }) },
      { path: "/demo", lazy: async () => ({ Component: (await import("./pages/DemoCaseLab")).DemoCaseLab }) },
      { path: "/claim-dna", lazy: async () => ({ Component: (await import("./pages/ClaimDnaLab")).ClaimDnaLab }) },
      { path: "/source-provenance", lazy: async () => ({ Component: (await import("./pages/SourceProvenanceLab")).SourceProvenanceLab }) },
      { path: "/evidence-reasoning", lazy: async () => ({ Component: (await import("./pages/EvidenceReasoningLab")).EvidenceReasoningLab }) },
      { path: "/evidence-graph", lazy: async () => ({ Component: (await import("./pages/EvidenceGraphLab")).EvidenceGraphLab }) },
      { path: "/narrative-evolution", lazy: async () => ({ Component: (await import("./pages/NarrativeEvolutionLab")).NarrativeEvolutionLab }) },
      { path: "/media-forensics", lazy: async () => ({ Component: (await import("./pages/MediaForensicsLab")).MediaForensicsLab }) },
      { path: "/risk-alerts", lazy: async () => ({ Component: (await import("./pages/RiskAlertsLab")).RiskAlertsLab }) },
      {
        path: "/verify",
        lazy: async () => ({ Component: (await import("./pages/VerifyClaim")).VerifyClaim }),
      },
      {
        path: "/verify-image",
        lazy: async () => ({ Component: (await import("./pages/VerifyClaim")).VerifyClaim }),
      },
      {
        path: "/history",
        lazy: async () => ({ Component: (await import("./pages/History")).History }),
      },
      {
        path: "/url-investigation",
        lazy: async () => ({ Component: (await import("./pages/UrlInvestigation")).UrlInvestigation }),
      },
      {
        path: "/trending",
        lazy: async () => ({ Component: (await import("./pages/TrendingNews")).TrendingNews }),
      },
      {
        path: "/settings",
        lazy: async () => ({ Component: (await import("./pages/Settings")).Settings }),
      },
    ],
  },
]);