import React from 'react';
import { NavLink } from 'react-router-dom';
import { 
  LayoutDashboard, 
  Video, 
  FileText, 
  Cpu, 
  MessageSquare, 
  Settings, 
  Sparkles,
  Radio
} from 'lucide-react';

export const Sidebar = () => {
  const navItems = [
    { path: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { path: '/lectures', label: 'Lecture Transcripts', icon: Video },
    { path: '/reports', label: 'Faculty Reports', icon: FileText },
    { path: '/pipelines', label: 'Pipeline Monitor', icon: Cpu },
    { path: '/qa', label: 'AI Board Q&A', icon: MessageSquare },
    { path: '/settings', label: 'Settings', icon: Settings },
  ];

  return (
    <aside className="sidebar">
      <div style={{ paddingBottom: '24px', borderBottom: '1px solid var(--border-color)', marginBottom: '20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <div style={{ 
            width: '38px', 
            height: '38px', 
            borderRadius: '10px', 
            background: 'var(--gradient-accent)', 
            display: 'flex', 
            alignItems: 'center', 
            justifyContent: 'center',
            boxShadow: '0 0 16px rgba(99, 102, 241, 0.5)'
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

      <nav style={{ flex: 1 }}>
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.path}
              to={item.path}
              className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
            >
              <Icon size={18} />
              <span>{item.label}</span>
            </NavLink>
          );
        })}
      </nav>

      {/* Server Status Footer */}
      <div className="glass-panel" style={{ padding: '12px 14px', borderRadius: '12px', marginTop: 'auto' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '6px' }}>
          <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)', fontWeight: 500 }}>Edge Server</span>
          <span className="badge badge-emerald">
            <span className="pulse-dot"></span> Online
          </span>
        </div>
        <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)', display: 'flex', alignItems: 'center', gap: '6px' }}>
          <Radio size={12} color="#10b981" /> RTX 4070 (12GB VRAM)
        </div>
      </div>
    </aside>
  );
};
