import "@fontsource-variable/ibm-plex-sans/wght.css";
import "@fontsource/atkinson-hyperlegible/400.css";
import "@fontsource/atkinson-hyperlegible/700.css";
import "@fontsource/ibm-plex-mono/400.css";
import "./styles.css";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router";
import { Shell } from "./Shell";
import { DisplaySettings } from "./pages/DisplaySettings";
import { NewRun } from "./pages/NewRun";
import { Models } from "./pages/Models";
import { LatestReport, RunReport } from "./pages/Report";
import { Routing } from "./pages/Routing";
import { Runs } from "./pages/Runs";
import { TestSets } from "./pages/TestSets";
import { Missing } from "./ui";

const client = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 2000 } } });
const root = document.getElementById("root");
if (!root) throw new Error("The page is missing its root element");

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<LatestReport />} />
            <Route path="runs" element={<Runs />} />
            <Route path="runs/new" element={<NewRun />} />
            <Route path="runs/:id" element={<RunReport />} />
            <Route path="routing" element={<Routing />} />
            <Route path="tests" element={<TestSets />} />
            <Route path="models" element={<Models />} />
            <Route path="display" element={<DisplaySettings />} />
            <Route path="*" element={<Missing />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
