import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AppLayout } from "./components/layout/AppLayout";
import { DashboardPage } from "./pages/DashboardPage";
import { DataSourcesPage } from "./pages/DataSourcesPage";
import { MatchingPage } from "./pages/MatchingPage";
import { ReviewQueuePage } from "./pages/ReviewQueuePage";
import { ProfileListPage } from "./pages/ProfileListPage";
import { ProfileDetailPage } from "./pages/ProfileDetailPage";
import { GraphPage } from "./pages/GraphPage";
import { AuditPage } from "./pages/AuditPage";
import { SettingsPage } from "./pages/SettingsPage";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppLayout />}>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/data-sources" element={<DataSourcesPage />} />
          <Route path="/matching" element={<MatchingPage />} />
          <Route path="/reviews" element={<ReviewQueuePage />} />
          <Route path="/profiles" element={<ProfileListPage />} />
          <Route path="/profiles/:id" element={<ProfileDetailPage />} />
          <Route path="/graph" element={<GraphPage />} />
          <Route path="/audit" element={<AuditPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<DashboardPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
