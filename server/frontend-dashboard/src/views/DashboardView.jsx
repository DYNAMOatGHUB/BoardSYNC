import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Eye, Mic, Sparkles, Activity, Clock, FileVideo,
  ArrowRight, CheckCircle2, AlertCircle, Loader,
  Layers, RefreshCw, Terminal
} from 'lucide-react';
import { getVisionHealth, listVisionJobs } from '../api/visionApi.js';
import { getAudioHealth } from '../api/audioApi.js';
import { getReasoningHealth } from '../api/reasoningApi.js';

const STATUS_COLOR = {
  COMPLETE:   '#34d399',
  FAILED:     '#f87171',
  ANALYZING:  '#818cf8',
  EXTRACTING: '#fbbf24',
  QUEUED:     '#94a3b8',
};

const PipelineCard = ({ icon: Icon, name, port, route, health, color }) => {
  const online = !!health;
  return (
    <div className="glass-panel" style={{ padding: '22px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '14px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <div style={{ padding: '8px', borderRadius: '10px', background: `rgba(${color},0.12)` }}>
            <Icon size={20} color={`rgb(${color})`} />
          </div>
          <div>
            <div style={{ fontWeight: 700, color: '#fff', fontSize: '0.95rem' }}>{name}</div>
            <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)', fontFamily: 'var(--font-mono)' }}>:{port} → {route}</div>
          </div>
        </div>
        {online
          ? <span className="badge badge-emerald"><span className="pulse-dot" /> ONLINE</span>
          : <span className="badge badge-rose">OFFLINE</span>
        }
      </div>
      {online && (
        <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)', display: 'flex', gap: '16px' }}>
          {health.active_jobs !== undefined && <span>Active Jobs: <strong style={{ color: '#fff' }}>{health.active_jobs}</strong></span>}
          {health.total_jobs  !== undefined && <span>Total Jobs: <strong style={{ color: '#fff' }}>{health.total_jobs}</strong></span>}
          {health.active_evaluations !== undefined && <span>Active Evals: <strong style={{ color: '#fff' }}>{health.active_evaluations}</strong></span>}
          {health.engine_status && !health.active_jobs && health.active_jobs !== 0 && (
            <span style={{ color: 'var(--accent-emerald)' }}>{health.engine_status}</span>
          )}
        </div>
      )}
      {!online && (
        <div style={{ fontSize: '0.8rem', color: '#f87171' }}>Service is not reachable. Check logs with: <code style={{ fontFamily: 'var(--font-mono)' }}>cat logs/{name}.log</code></div>
      )}
    </div>
  );
};

export const DashboardView = () => {
  const navigate = useNavigate();
  const [health, setHealth]       = useState({ vision: null, audio: null, reasoning: null });
  const [jobs, setJobs]           = useState([]);
  const [jobsLoading, setJobsLoading] = useState(true);
  const [lastRefresh, setLastRefresh] = useState(null);

  const fetchAll = async () => {
    const [v, a, r] = await Promise.allSettled([
      getVisionHealth(), getAudioHealth(), getReasoningHealth()
    ]);
    setHealth({
      vision:    v.status === 'fulfilled' ? v.value : null,
      audio:     a.status === 'fulfilled' ? a.value : null,
      reasoning: r.status === 'fulfilled' ? r.value : null,
    });
    // Fetch real job list from vision pipeline
    try {
      const { jobs: list } = await listVisionJobs();
      setJobs(list || []);
    } catch { setJobs([]); }
    setJobsLoading(false);
    setLastRefresh(new Date());
  };

  useEffect(() => {
    fetchAll();
    const t = setInterval(fetchAll, 30000);
    return () => clearInterval(t);
  }, []);

  const onlineCount = [health.vision, health.audio, health.reasoning].filter(Boolean).length;

  return (
    <div>
      {/* ── Top bar ── */}
      <div className="glass-panel" style={{ padding: '20px 24px', marginBottom: '24px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h2 style={{ fontSize: '1.4rem', color: '#fff', fontWeight: 700 }}>System Overview</h2>
          <p style={{ fontSize: '0.84rem', color: 'var(--text-muted)', marginTop: '2px' }}>
            {onlineCount}/3 pipelines online
            {lastRefresh && <span style={{ marginLeft: '12px', fontSize: '0.78rem', color: 'var(--text-dim)' }}>
              Last refresh: {lastRefresh.toLocaleTimeString()}
            </span>}
          </p>
        </div>
        <button onClick={fetchAll} className="glass-button" title="Refresh health">
          <RefreshCw size={15} /> Refresh
        </button>
      </div>

      {/* ── Pipeline Health Cards ── */}
      <div className="metrics-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', marginBottom: '28px' }}>
        <PipelineCard icon={Eye}      name="pipeline-vision"    port={8101} route="/api/vision/"    health={health.vision}    color="99,102,241" />
        <PipelineCard icon={Mic}      name="pipeline-audio"     port={8100} route="/api/audio/"     health={health.audio}     color="16,185,129" />
        <PipelineCard icon={Sparkles} name="pipeline-reasoning" port={8102} route="/api/reasoning/" health={health.reasoning} color="245,158,11" />
      </div>

      {/* ── Quick Start Guide (shown when no jobs) ── */}
      {!jobsLoading && jobs.length === 0 && (
        <div className="glass-panel" style={{ padding: '32px', marginBottom: '24px' }}>
          <h3 style={{ fontSize: '1.1rem', color: '#fff', fontWeight: 700, marginBottom: '20px', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Terminal size={18} color="var(--accent-primary)" /> Getting Started
          </h3>
          <div style={{ display: 'flex', gap: '16px', flexWrap: 'wrap' }}>
            {[
              { step: '1', label: 'Process a Lecture', desc: 'Upload a .mp4 and .wav to run the vision + audio pipelines', route: '/process', color: 'var(--accent-primary)' },
              { step: '2', label: 'View Results', desc: 'See extracted smartboard states and the audio transcript', route: '/process', color: 'var(--accent-secondary)' },
              { step: '3', label: 'Generate Report', desc: 'Run the reasoning pipeline to produce a faculty evaluation', route: '/reports', color: 'var(--accent-amber)' },
            ].map(s => (
              <div key={s.step} onClick={() => navigate(s.route)}
                style={{ flex: '1 1 200px', padding: '18px', borderRadius: '12px', border: '1px solid var(--border-color)', cursor: 'pointer', transition: 'all 0.2s', background: 'rgba(255,255,255,0.02)' }}
                onMouseEnter={e => e.currentTarget.style.borderColor = s.color}
                onMouseLeave={e => e.currentTarget.style.borderColor = 'var(--border-color)'}
              >
                <div style={{ fontSize: '1.8rem', fontWeight: 900, color: s.color, lineHeight: 1, marginBottom: '8px' }}>{s.step}</div>
                <div style={{ fontWeight: 700, color: '#fff', marginBottom: '6px' }}>{s.label}</div>
                <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>{s.desc}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ── Recent Vision Jobs ── */}
      <div className="glass-panel" style={{ padding: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px', flexWrap: 'wrap', gap: '12px' }}>
          <div>
            <h3 style={{ fontSize: '1.1rem', color: '#fff', fontWeight: 700 }}>Recent Vision Jobs</h3>
            <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Jobs processed by pipeline-vision this session</p>
          </div>
          <button onClick={() => navigate('/process')} className="glass-button glass-button-primary" style={{ fontSize: '0.85rem' }}>
            <FileVideo size={15} /> Process New Lecture <ArrowRight size={14} />
          </button>
        </div>

        {jobsLoading ? (
          <div className="empty-state">
            <Loader size={28} color="var(--accent-primary)" className="spin" />
            <span>Loading jobs...</span>
          </div>
        ) : jobs.length === 0 ? (
          <div className="empty-state">
            <Layers size={40} color="var(--text-dim)" />
            <div style={{ fontWeight: 600, color: '#fff' }}>No jobs yet</div>
            <div style={{ fontSize: '0.85rem' }}>Upload a lecture video in Process Lecture to get started.</div>
            <button onClick={() => navigate('/process')} className="glass-button glass-button-primary">
              Go to Process Lecture <ArrowRight size={14} />
            </button>
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: '0.88rem' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)', fontSize: '0.78rem', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                  <th style={{ padding: '10px 14px' }}>Job ID</th>
                  <th style={{ padding: '10px 14px' }}>File</th>
                  <th style={{ padding: '10px 14px' }}>Status</th>
                  <th style={{ padding: '10px 14px' }}>Frames</th>
                  <th style={{ padding: '10px 14px' }}>Time</th>
                </tr>
              </thead>
              <tbody>
                {jobs.map(job => (
                  <tr key={job.job_id} className="table-row-hover" style={{ borderBottom: '1px solid rgba(255,255,255,0.04)' }}>
                    <td style={{ padding: '13px 14px', fontFamily: 'var(--font-mono)', fontSize: '0.78rem', color: 'var(--text-dim)' }}>
                      {job.job_id.slice(0, 8)}...
                    </td>
                    <td style={{ padding: '13px 14px', color: '#e2e8f0', fontWeight: 600 }}>
                      {job.original_file || '—'}
                      {job.file_size_mb && <span style={{ marginLeft: '6px', fontSize: '0.75rem', color: 'var(--text-dim)' }}>{job.file_size_mb} MB</span>}
                    </td>
                    <td style={{ padding: '13px 14px' }}>
                      <span style={{ fontWeight: 700, fontSize: '0.78rem', color: STATUS_COLOR[job.status] || '#94a3b8',
                        background: `${STATUS_COLOR[job.status] || '#94a3b8'}18`,
                        border: `1px solid ${STATUS_COLOR[job.status] || '#94a3b8'}40`,
                        padding: '3px 9px', borderRadius: '8px'
                      }}>
                        {job.status}
                      </span>
                    </td>
                    <td style={{ padding: '13px 14px', color: 'var(--text-muted)' }}>
                      {job.frame_count ?? <span style={{ color: 'var(--text-dim)' }}>—</span>}
                    </td>
                    <td style={{ padding: '13px 14px', color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: '5px' }}>
                      <Clock size={13} />
                      {job.elapsed_seconds ? `${job.elapsed_seconds.toFixed(1)}s` : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
