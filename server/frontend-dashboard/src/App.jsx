import React from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { Sidebar } from './components/Sidebar';
import { Header } from './components/Header';
import { DashboardView }       from './views/DashboardView';
import { ProcessLectureView }  from './views/ProcessLectureView';
import { ReportsView }         from './views/ReportsView';
import { PipelinesView }       from './views/PipelinesView';

const pageTitles = {
  '/':          'System Overview',
  '/dashboard': 'System Overview',
  '/process':   'Process Lecture',
  '/reports':   'Faculty Evaluation Report',
  '/pipelines': 'Pipeline Monitor',
};

const MainLayout = () => {
  const location = useLocation();
  const title = pageTitles[location.pathname] || 'BoardSYNC';

  return (
    <div className="app-container">
      <Sidebar />
      <main className="main-content">
        <Header pageTitle={title} />
        <Routes>
          <Route path="/"          element={<Navigate to="/dashboard" replace />} />
          <Route path="/dashboard" element={<DashboardView />} />
          <Route path="/process"   element={<ProcessLectureView />} />
          <Route path="/reports"   element={<ReportsView />} />
          <Route path="/pipelines" element={<PipelinesView />} />
          <Route path="*"          element={<Navigate to="/dashboard" replace />} />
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
