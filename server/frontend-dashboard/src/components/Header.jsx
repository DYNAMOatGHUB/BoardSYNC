import React from 'react';
import { Search, Bell, ShieldCheck, UserCheck } from 'lucide-react';

export const Header = ({ pageTitle = 'Dashboard' }) => {
  return (
    <header style={{ 
      display: 'flex', 
      alignItems: 'center', 
      justifyContent: 'space-between', 
      marginBottom: '28px',
      paddingBottom: '16px',
      borderBottom: '1px solid var(--border-color)'
    }}>
      <div>
        <h1 style={{ fontSize: '1.75rem', fontWeight: '800', color: '#ffffff' }}>{pageTitle}</h1>
        <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
          System Path: <code style={{ color: 'var(--accent-primary)', fontFamily: 'var(--font-mono)' }}>/dashboard-frontend/{pageTitle.toLowerCase().replace(/\s+/g, '-')}</code>
        </p>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
        {/* Quick Search */}
        <div style={{ position: 'relative', width: '260px' }}>
          <Search size={16} color="var(--text-muted)" style={{ position: 'absolute', left: '12px', top: '50%', transform: 'translateY(-50%)' }} />
          <input
            type="text"
            placeholder="Search lectures, topics, math..."
            style={{
              width: '100%',
              padding: '8px 12px 8px 36px',
              borderRadius: '10px',
              background: 'rgba(255, 255, 255, 0.05)',
              border: '1px solid var(--border-color)',
              color: 'var(--text-main)',
              fontSize: '0.85rem',
              outline: 'none'
            }}
          />
        </div>

        <button className="glass-button" style={{ padding: '8px 12px' }}>
          <Bell size={18} color="var(--accent-amber)" />
          <span style={{ fontSize: '0.75rem', background: 'var(--accent-rose)', color: '#fff', borderRadius: '50%', padding: '2px 6px' }}>2</span>
        </button>

        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', paddingLeft: '12px', borderLeft: '1px solid var(--border-color)' }}>
          <div style={{
            width: '36px',
            height: '36px',
            borderRadius: '50%',
            background: 'var(--gradient-emerald)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontWeight: 700
          }}>
            HD
          </div>
          <div>
            <div style={{ fontSize: '0.85rem', fontWeight: 600, color: '#ffffff' }}>HoD Reviewer</div>
            <div style={{ fontSize: '0.72rem', color: 'var(--accent-emerald)', display: 'flex', alignItems: 'center', gap: '4px' }}>
              <ShieldCheck size={12} /> Admin Auth
            </div>
          </div>
        </div>
      </div>
    </header>
  );
};
