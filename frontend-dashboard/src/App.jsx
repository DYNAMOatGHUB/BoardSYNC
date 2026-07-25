import React from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { Sidebar } from './components/Sidebar';
import { Header } from './components/Header';
import { DashboardView } from './views/DashboardView';
import { LecturesView } from './views/LecturesView';
import { ReportsView } from './views/ReportsView';
import { PipelinesView } from './views/PipelinesView';
import { QAAssistantView } from './views/QAAssistantView';
import { SettingsView } from './views/SettingsView';

const MainLayout = () => {
  const location = useLocation();

  const getPageTitle = (pathname) => {
    switch (pathname) {
      case '/dashboard':
      case '/':
        return 'Overview Dashboard';
      case '/lectures':
        return 'Lecture Board Transcripts';
      case '/reports':
        return 'Faculty Performance Reports';
      case '/pipelines':
        return 'Pipeline System Monitor';
      case '/qa':
        return 'AI Board Q&A Assistant';
      case '/settings':
        return 'System Settings';
      default:
        return 'Dashboard';
    }
  };

  return (
    <div className="app-container">
      <Sidebar />
      <main className="main-content">
        <Header pageTitle={getPageTitle(location.pathname)} />
        <Routes>
          <Route path="/" element={<Navigate to="/dashboard" replace />} />
          <Route path="/dashboard" element={<DashboardView />} />
          <Route path="/lectures" element={<LecturesView />} />
          <Route path="/reports" element={<ReportsView />} />
          <Route path="/pipelines" element={<PipelinesView />} />
          <Route path="/qa" element={<QAAssistantView />} />
          <Route path="/settings" element={<SettingsView />} />
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </main>
    </div>
  );
};

export default function App() {
  return (
    <Router>
      <MainLayout />
    </Router>
  );
}
