import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { mockLectures } from '../data/mockData';
import { getVisionHealth } from '../api/visionApi.js';
import { getAudioHealth } from '../api/audioApi.js';
import { getReasoningHealth } from '../api/reasoningApi.js';
import { 
  Video, 
  Award, 
  CheckCircle2, 
  Layers, 
  ArrowRight, 
  Play, 
  Clock, 
  Zap, 
  Sparkles,
  TrendingUp,
  FileSpreadsheet
} from 'lucide-react';
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts';

export const DashboardView = () => {
  const navigate = useNavigate();

  const [pipelineHealth, setPipelineHealth] = useState({ vision: null, audio: null, reasoning: null });

  useEffect(() => {
    const check = async () => {
      const results = await Promise.allSettled([
        getVisionHealth(), getAudioHealth(), getReasoningHealth()
      ]);
      setPipelineHealth({
        vision:    results[0].status === 'fulfilled' ? results[0].value : null,
        audio:     results[1].status === 'fulfilled' ? results[1].value : null,
        reasoning: results[2].status === 'fulfilled' ? results[2].value : null,
      });
    };
    check();
    const t = setInterval(check, 30000);
    return () => clearInterval(t);
  }, []);

  const chartData = [
    { day: 'Mon', score: 82, ssimStates: 24 },
    { day: 'Tue', score: 85, ssimStates: 28 },
    { day: 'Wed', score: 89, ssimStates: 32 },
    { day: 'Thu', score: 92, ssimStates: 38 },
    { day: 'Fri', score: 87, ssimStates: 30 }
  ];

  return (
    <div>
      {/* Metric Summary Cards */}
      <div className="metrics-grid">
        <div className="glass-panel" style={{ padding: '20px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
            <span style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>Total Evaluated Lectures</span>
            <div style={{ padding: '8px', borderRadius: '8px', background: 'rgba(99, 102, 241, 0.15)', color: 'var(--accent-primary)' }}>
              <Video size={20} />
            </div>
          </div>
          <div style={{ fontSize: '2rem', fontWeight: 800, color: '#ffffff' }}>48</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--accent-emerald)', marginTop: '4px', display: 'flex', alignItems: 'center', gap: '4px' }}>
            <TrendingUp size={14} /> +12% from last week
          </div>
        </div>

        <div className="glass-panel" style={{ padding: '20px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
            <span style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>Avg Board Legibility</span>
            <div style={{ padding: '8px', borderRadius: '8px', background: 'rgba(16, 185, 129, 0.15)', color: 'var(--accent-emerald)' }}>
              <Award size={20} />
            </div>
          </div>
          <div style={{ fontSize: '2rem', fontWeight: 800, color: '#ffffff' }}>89.5 <span style={{ fontSize: '1rem', color: 'var(--text-dim)' }}>/ 100</span></div>
          <div style={{ fontSize: '0.78rem', color: 'var(--accent-emerald)', marginTop: '4px' }}>High Clarity (Qwen2.5-VL OCR)</div>
        </div>

        <div className="glass-panel" style={{ padding: '20px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
            <span style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>Curriculum Coverage</span>
            <div style={{ padding: '8px', borderRadius: '8px', background: 'rgba(245, 158, 11, 0.15)', color: 'var(--accent-amber)' }}>
              <CheckCircle2 size={20} />
            </div>
          </div>
          <div style={{ fontSize: '2rem', fontWeight: 800, color: '#ffffff' }}>91.2%</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '4px' }}>5.4 Topics / Lecture Avg</div>
        </div>

        <div className="glass-panel" style={{ padding: '20px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
            <span style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>SSIM Extraction Efficiency</span>
            <div style={{ padding: '8px', borderRadius: '8px', background: 'rgba(139, 92, 246, 0.15)', color: 'var(--accent-secondary)' }}>
              <Layers size={20} />
            </div>
          </div>
          <div style={{ fontSize: '2rem', fontWeight: 800, color: '#ffffff' }}>99.2%</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--accent-primary)', marginTop: '4px' }}>Skipped 4,200 noisy frames</div>
        </div>
      </div>

      {/* Main Grid: Active Capture Feed & Performance Trend */}
      <div className="content-grid" style={{ marginBottom: '32px' }}>
        {/* Left: Active Lecture Streams */}
        <div className="glass-panel" style={{ padding: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
            <div>
              <h3 style={{ fontSize: '1.2rem', color: '#ffffff', fontWeight: 700 }}>Live Classroom Edge Stream</h3>
              <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Connected via Edge APK on Android Camera Node</p>
            </div>
            <span className="badge badge-emerald">
              <span className="pulse-dot"></span> LIVE RECORDING
            </span>
          </div>

          {/* Video Mockup Frame */}
          <div style={{ 
            position: 'relative', 
            borderRadius: '12px', 
            overflow: 'hidden', 
            background: '#040711',
            aspectRatio: '16/9',
            border: '1px solid var(--border-color)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center'
          }}>
            <img 
              src="https://images.unsplash.com/photo-1524178232363-1fb2b075b655?auto=format&fit=crop&w=1200&q=80" 
              alt="Classroom Lecture" 
              style={{ width: '100%', height: '100%', objectFit: 'cover', opacity: 0.8 }}
            />
            <div style={{
              position: 'absolute',
              top: '12px',
              left: '12px',
              background: 'rgba(0,0,0,0.75)',
              padding: '6px 12px',
              borderRadius: '8px',
              backdropFilter: 'blur(8px)',
              fontSize: '0.8rem',
              display: 'flex',
              alignItems: 'center',
              gap: '8px'
            }}>
              <span style={{ width: '8px', height: '8px', borderRadius: '50%', background: '#ef4444' }}></span>
              Hall A-101 (CS-401 OS Kernel)
            </div>

            <div style={{
              position: 'absolute',
              bottom: '12px',
              left: '12px',
              right: '12px',
              background: 'rgba(9, 13, 22, 0.85)',
              padding: '12px 16px',
              borderRadius: '10px',
              backdropFilter: 'blur(12px)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between'
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                <Zap size={18} color="var(--accent-amber)" />
                <div>
                  <div style={{ fontSize: '0.8rem', fontWeight: 600, color: '#fff' }}>SSIM Stability Index: 0.988</div>
                  <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Stable state detected — Transcribing board context...</div>
                </div>
              </div>
              <button 
                onClick={() => navigate('/lectures')}
                className="glass-button glass-button-primary" 
                style={{ fontSize: '0.8rem', padding: '6px 12px' }}
              >
                Inspect Boards <ArrowRight size={14} />
              </button>
            </div>
          </div>
        </div>

        {/* Right: Score Trend */}
        <div className="glass-panel" style={{ padding: '24px', display: 'flex', flexDirection: 'column' }}>
          <h3 style={{ fontSize: '1.2rem', color: '#ffffff', fontWeight: 700, marginBottom: '4px' }}>Teaching Score Trend</h3>
          <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '20px' }}>Weekly score evolution based on board OCR & audio</p>
          
          <div style={{ flex: 1, minHeight: '200px' }}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={chartData}>
                <defs>
                  <linearGradient id="scoreColor" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#6366f1" stopOpacity={0.4}/>
                    <stop offset="95%" stopColor="#6366f1" stopOpacity={0}/>
                  </linearGradient>
                </defs>
                <XAxis dataKey="day" stroke="#64748b" fontSize={12} />
                <YAxis stroke="#64748b" fontSize={12} domain={[70, 100]} />
                <Tooltip 
                  contentStyle={{ background: '#121826', borderColor: '#6366f1', borderRadius: '8px', color: '#fff' }}
                />
                <Area type="monotone" dataKey="score" stroke="#6366f1" strokeWidth={3} fillOpacity={1} fill="url(#scoreColor)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Recent Lecture Evaluations Table */}
      <div className="glass-panel" style={{ padding: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
          <div>
            <h3 style={{ fontSize: '1.2rem', color: '#ffffff', fontWeight: 700 }}>Recent Evaluated Lectures</h3>
            <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Click on any lecture to view extracted board states and LaTeX notes</p>
          </div>
          <button onClick={() => navigate('/lectures')} className="glass-button">
            View All Lectures
          </button>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: '0.9rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)' }}>
                <th style={{ padding: '12px 16px' }}>Lecture & Faculty</th>
                <th style={{ padding: '12px 16px' }}>Dept</th>
                <th style={{ padding: '12px 16px' }}>Date</th>
                <th style={{ padding: '12px 16px' }}>Board States</th>
                <th style={{ padding: '12px 16px' }}>Evaluation Score</th>
                <th style={{ padding: '12px 16px' }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {mockLectures.map((lec) => (
                <tr 
                  key={lec.id} 
                  style={{ borderBottom: '1px solid rgba(255,255,255,0.05)', transition: 'background 0.2s' }}
                  className="table-row-hover"
                >
                  <td style={{ padding: '16px' }}>
                    <div style={{ fontWeight: 600, color: '#ffffff' }}>{lec.title}</div>
                    <div style={{ fontSize: '0.78rem', color: 'var(--accent-primary)', fontFamily: 'var(--font-mono)' }}>{lec.code} • {lec.faculty}</div>
                  </td>
                  <td style={{ padding: '16px', color: 'var(--text-muted)' }}>{lec.department}</td>
                  <td style={{ padding: '16px', color: 'var(--text-muted)' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <Clock size={14} /> {lec.date}
                    </div>
                  </td>
                  <td style={{ padding: '16px' }}>
                    <span className="badge badge-indigo">
                      <Layers size={12} /> {lec.boardStatesCount} SSIM States
                    </span>
                  </td>
                  <td style={{ padding: '16px' }}>
                    <span style={{
                      fontWeight: 700,
                      color: lec.score >= 90 ? '#34d399' : '#818cf8',
                      background: lec.score >= 90 ? 'rgba(16, 185, 129, 0.15)' : 'rgba(99, 102, 241, 0.15)',
                      padding: '4px 10px',
                      borderRadius: '8px',
                      border: '1px solid rgba(255,255,255,0.1)'
                    }}>
                      {lec.score} / 100
                    </span>
                  </td>
                  <td style={{ padding: '16px' }}>
                    <div style={{ display: 'flex', gap: '8px' }}>
                      <button 
                        onClick={() => navigate('/lectures')} 
                        className="glass-button" 
                        style={{ fontSize: '0.8rem', padding: '6px 12px' }}
                      >
                        <Play size={14} /> Board Notes
                      </button>
                      <button 
                        onClick={() => navigate('/reports')} 
                        className="glass-button" 
                        style={{ fontSize: '0.8rem', padding: '6px 12px' }}
                      >
                        <FileSpreadsheet size={14} /> Report
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
