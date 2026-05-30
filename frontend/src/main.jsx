import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import Integrations from "./pages/Integrations";
import IntegrationStatus from "./pages/IntegrationStatus";
import ControlDashboard from "./pages/ControlDashboard";
import EvidenceExplorer from "./pages/EvidenceExplorer";
import FailedResources from "./pages/FailedResources";
import ReviewQueue from "./pages/ReviewQueue";
import Reports from "./pages/Reports";
import "./index.css";

const TENANT_ID = "demo-tenant";

const NAV_ITEMS = [
  { to: "/integrations", label: "Connect", end: false },
  { to: "/integration-status", label: "Integration Status" },
  { to: "/controls", label: "Controls" },
  { to: "/evidence", label: "Evidence" },
  { to: "/failed", label: "Failed Resources" },
  { to: "/review", label: "Review Queue" },
  { to: "/reports", label: "Reports" },
];

function App() {
  return (
    <BrowserRouter>
      <div className="app">
        <header className="header">
          <h1>
            <span>GRACE</span> Compliance Platform
          </h1>
          <nav className="nav">
            {NAV_ITEMS.map((item) => (
              <NavLink key={item.to} to={item.to} end={item.end ?? item.to === "/"}>
                {item.label}
              </NavLink>
            ))}
          </nav>
        </header>
        <main className="main">
          <Routes>
            <Route path="/" element={<Integrations tenantId={TENANT_ID} />} />
            <Route path="/integrations" element={<Integrations tenantId={TENANT_ID} />} />
            <Route path="/integration-status" element={<IntegrationStatus tenantId={TENANT_ID} />} />
            <Route path="/controls" element={<ControlDashboard tenantId={TENANT_ID} />} />
            <Route path="/dashboard" element={<ControlDashboard tenantId={TENANT_ID} />} />
            <Route path="/evidence" element={<EvidenceExplorer tenantId={TENANT_ID} />} />
            <Route path="/failed" element={<FailedResources tenantId={TENANT_ID} />} />
            <Route path="/review" element={<ReviewQueue tenantId={TENANT_ID} />} />
            <Route path="/reports" element={<Reports tenantId={TENANT_ID} />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
