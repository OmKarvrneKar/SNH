import { lazy, Suspense, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AppShellLayout } from "./components/AppShellLayout";
import { MemoryDetailDrawer } from "./components/MemoryDetailDrawer";
import { RouteErrorBoundary } from "./components/RouteErrorBoundary";
import { ThemeProvider } from "./context/ThemeContext";
import { DashboardPage } from "./pages/DashboardPage";

const AskMemoryMeshPage = lazy(() => import("./pages/AskMemoryMeshPage").then((page) => ({ default: page.AskMemoryMeshPage })));
const ConflictsPage = lazy(() => import("./pages/ConflictsPage").then((page) => ({ default: page.ConflictsPage })));
const EvaluationPage = lazy(() => import("./pages/EvaluationPage").then((page) => ({ default: page.EvaluationPage })));
const ImpactAnalysisPage = lazy(() => import("./pages/ImpactAnalysisPage").then((page) => ({ default: page.ImpactAnalysisPage })));
const IngestPage = lazy(() => import("./pages/IngestPage").then((page) => ({ default: page.IngestPage })));
const MemoryArenaPage = lazy(() => import("./pages/MemoryArenaPage").then((page) => ({ default: page.MemoryArenaPage })));
const MemoryExplorerPage = lazy(() => import("./pages/MemoryExplorerPage").then((page) => ({ default: page.MemoryExplorerPage })));
const MemoryGraphPage = lazy(() => import("./pages/MemoryGraphPage").then((page) => ({ default: page.MemoryGraphPage })));
const TimelinePage = lazy(() => import("./pages/TimelinePage").then((page) => ({ default: page.TimelinePage })));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      refetchOnWindowFocus: false,
    },
  },
});

function AppRoutes() {
  const [selectedMemoryId, setSelectedMemoryId] = useState<string | null>(null);
  const { pathname } = useLocation();

  return (
    <>
          <AppShellLayout>
            <RouteErrorBoundary key={pathname}>
            <Suspense fallback={<p role="status" className="text-sm text-zinc-400">Loading page…</p>}>
              <Routes>
                <Route path="/" element={<DashboardPage onSelectMemory={setSelectedMemoryId} />} />
                <Route path="/ask" element={<AskMemoryMeshPage onSelectMemory={setSelectedMemoryId} />} />
                <Route path="/memories" element={<MemoryExplorerPage onSelectMemory={setSelectedMemoryId} />} />
                <Route path="/ingest" element={<IngestPage onSelectMemory={setSelectedMemoryId} />} />
                <Route path="/timeline" element={<TimelinePage onSelectMemory={setSelectedMemoryId} />} />
                <Route path="/conflicts" element={<ConflictsPage onSelectMemory={setSelectedMemoryId} />} />
                <Route path="/graph" element={<MemoryGraphPage onSelectMemory={setSelectedMemoryId} />} />
                <Route path="/impact" element={<ImpactAnalysisPage onSelectMemory={setSelectedMemoryId} />} />
                <Route path="/arena" element={<MemoryArenaPage />} />
                <Route path="/evaluation" element={<EvaluationPage />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </Suspense>
            </RouteErrorBoundary>
          </AppShellLayout>

          <MemoryDetailDrawer
            memoryId={selectedMemoryId}
            onClose={() => setSelectedMemoryId(null)}
            onSelectMemory={setSelectedMemoryId}
          />
    </>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </ThemeProvider>
    </QueryClientProvider>
  );
}

export default App;

