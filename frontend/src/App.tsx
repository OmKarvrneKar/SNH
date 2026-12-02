import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShellLayout } from "./components/AppShellLayout";
import { MemoryDetailDrawer } from "./components/MemoryDetailDrawer";
import { ThemeProvider } from "./context/ThemeContext";
import { AskMemoryMeshPage } from "./pages/AskMemoryMeshPage";
import { ConflictsPage } from "./pages/ConflictsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { EvaluationPage } from "./pages/EvaluationPage";
import { ImpactAnalysisPage } from "./pages/ImpactAnalysisPage";
import { IngestPage } from "./pages/IngestPage";
import { MemoryArenaPage } from "./pages/MemoryArenaPage";
import { MemoryExplorerPage } from "./pages/MemoryExplorerPage";
import { MemoryGraphPage } from "./pages/MemoryGraphPage";
import { TimelinePage } from "./pages/TimelinePage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      refetchOnWindowFocus: false,
    },
  },
});

export function App() {
  const [selectedMemoryId, setSelectedMemoryId] = useState<string | null>(null);

  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <BrowserRouter>
          <AppShellLayout>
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
          </AppShellLayout>

          <MemoryDetailDrawer
            memoryId={selectedMemoryId}
            onClose={() => setSelectedMemoryId(null)}
            onSelectMemory={setSelectedMemoryId}
          />
        </BrowserRouter>
      </ThemeProvider>
    </QueryClientProvider>
  );
}

export default App;

