import React, { useEffect, useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  FileVideo,
  FileText,
  Cpu,
  Sparkles,
  Activity
} from 'lucide-react';
import { getVisionHealth } from '../api/visionApi.js';
import { getAudioHealth } from '../api/audioApi.js';
import { getReasoningHealth } from '../api/reasoningApi.js';

const navItems = [
  { path: '/dashboard', label: 'System Overview',  icon: LayoutDashboard },
  { path: '/process',   label: 'Process Lecture',  icon: FileVideo },
  { path: '/reports',   label: 'Evaluation Report',icon: FileText },
  { path: '/pipelines', label: 'Pipeline Monitor', icon: Cpu },
];

export const Sidebar = () => {
  const [allOnline, setAllOnline] = useState(null); // null = loading

  useEffect(() => {
    const check = async () => {
      const [v, a, r] = await Promise.allSettled([
        getVisionHealth(), getAudioHealth(), getReasoningHealth()
      ]);
      const count = [v, a, r].filter(x => x.status === 'fulfilled').length;
      setAllOnline(count);
    };
    check();
    const t = setInterval(check, 30000);
    return () => clearInterval(t);
  }, []);

  const dotColor =
    allOnline === null ? '#64748b' :
    allOnline === 3    ? '#10b981' :
    allOnline === 0    ? '#f43f5e' :
                         '#f59e0b';

  const dotLabel =
    allOnline === null ? 'Checking…' :
    allOnline === 3    ? '3/3 Online' :
    allOnline === 0    ? 'All Offline' :
                         `${allOnline}/3 Online`;

  return (
    <aside className="sidebar">
      {/* Logo */}
      <div style={{ paddingBottom: '24px', borderBottom: '1px solid var(--border-color)', marginBottom: '20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <div style={{
            width: '38px', height: '38px', borderRadius: '10px',
            background: 'var(--gradient-accent)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            boxShadow: '0 0 16px rgba(99,102,241,0.5)'
          }}>
            <Sparkles size={22} color="#ffffff" />
          </div>
          <div>
            <h2 style={{ fontSize: '1.25rem', fontWeight: '700', color: '#ffffff', lineHeight: 1.1 }}>
              Board<span style={{ color: 'var(--accent-primary)' }}>SYNC</span>
            </h2>
            <p style={{ fontSize: '0.75rem', color: 'var(--text-dim)', marginTop: '2px' }}>AI Lecture Evaluation</p>
          </div>
        </div>
      </div>

      {/* Navigation */}
      <nav style={{ flex: 1 }}>
        {navItems.map(({ path, label, icon: Icon }) => (
          <NavLink
            key={path}
            to={path}
            className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
          >
            <Icon size={18} />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      {/* Live System Health Footer */}
      <div className="glass-panel" style={{ padding: '12px 14px', borderRadius: '12px', marginTop: 'auto' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '6px' }}>
          <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)', fontWeight: 500 }}>Pipeline Health</span>
          <span style={{
            display: 'inline-flex', alignItems: 'center', gap: '5px',
            fontSize: '0.72rem', fontWeight: 700,
            color: dotColor, background: `${dotColor}18`,
            padding: '3px 8px', borderRadius: '20px',
            border: `1px solid ${dotColor}40`
          }}>
            <span style={{ width: '6px', height: '6px', borderRadius: '50%', background: dotColor, animation: allOnline === 3 ? 'pulse-ring 1.5s infinite' : 'none' }} />
            {dotLabel}
          </span>
        </div>
        <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)', display: 'flex', alignItems: 'center', gap: '6px' }}>
          <Activity size={12} color="var(--text-dim)" /> Vision · Audio · Reasoning
        </div>
      </div>
    </aside>
  );
};
