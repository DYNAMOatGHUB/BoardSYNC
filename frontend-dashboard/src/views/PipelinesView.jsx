import React, { useState, useEffect, useRef } from 'react';
import {
  Cpu, Eye, Mic, Sparkles, Smartphone,
  Upload, CheckCircle2, RefreshCw, Server,
  Zap, AlertCircle, Loader, Clock
} from 'lucide-react';
import { getVisionHealth, uploadVideoForProcessing, pollVisionJob } from '../api/visionApi.js';
import { getAudioHealth } from '../api/audioApi.js';
import { getReasoningHealth } from '../api/reasoningApi.js';

// ── Polling interval for job status ──
const POLL_INTERVAL_MS = 3000;

export const PipelinesView = () => {
  // ── Engine health state ──
  const [health, setHealth] = useState({ vision: null, audio: null, reasoning: null });

  // ── Video upload + job tracking ──
  const [uploading, setUploading]       = useState(false);
  const [currentJob, setCurrentJob]     = useState(null);  // full job object from API
  const [uploadError, setUploadError]   = useState(null);
  const fileInputRef = useRef(null);

  // ── Fetch health on mount and every 30s ──
  useEffect(() => {
    fetchAllHealth();
    const timer = setInterval(fetchAllHealth, 30000);
    return () => clearInterval(timer);
  }, []);

  const fetchAllHealth = async () => {
    const results = await Promise.allSettled([
      getVisionHealth(),
      getAudioHealth(),
      getReasoningHealth(),
    ]);
    setHealth({
      vision:    results[0].status === 'fulfilled' ? results[0].value : null,
      audio:     results[1].status === 'fulfilled' ? results[1].value : null,
      reasoning: results[2].status === 'fulfilled' ? results[2].value : null,
    });
  };

  const statusBadge = (h) => {
    if (!h) return <span className="badge" style={{ background: 'rgba(239,68,68,0.2)', color: '#f87171' }}>OFFLINE ❌</span>;
    return <span className="badge badge-emerald">ONLINE ✅</span>;
  };

  // ── Handle real .mp4 upload ──
  const handleFileChange = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.mp4')) {
      setUploadError('Only .mp4 files are accepted by pipeline-vision.');
      return;
    }

    setUploading(true);
    setUploadError(null);
    setCurrentJob({ status: 'UPLOADING', stage: `Uploading ${file.name} (${(file.size / 1024 / 1024).toFixed(1)} MB)...` });

    try {
      // 1. Upload the file — pipeline-vision returns a job_id immediately (202)
      const { job_id } = await uploadVideoForProcessing(file);

      setCurrentJob({ status: 'QUEUED', stage: 'Upload complete — pipeline queued...', job_id });

      // 2. Poll until COMPLETE or FAILED
      await pollVisionJob(
        job_id,
        (job) => {
          setCurrentJob(job);
          // Persist completed job ID so ReportsView can trigger an evaluation
          if (job.status === 'COMPLETE') {
            sessionStorage.setItem('lastVisionJobId', job_id);
          }
        },
        POLL_INTERVAL_MS,
      );

    } catch (err) {
      setUploadError(err.message);
      setCurrentJob(null);
    } finally {
      setUploading(false);
      // Reset file input so the same file can be re-uploaded
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const jobStatusColor = (status) => {
    switch (status) {
      case 'COMPLETE':  return '#34d399';
      case 'FAILED':    return '#f87171';
      case 'ANALYZING': return '#818cf8';
      case 'EXTRACTING': return '#fbbf24';
      default:          return '#94a3b8';
    }
  };

  return (
    <div>
      {/* Header Banner */}
      <div className="glass-panel" style={{ padding: '24px', marginBottom: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '16px' }}>
          <div>
            <h2 style={{ fontSize: '1.4rem', color: '#ffffff', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Cpu color="var(--accent-primary)" /> Computation Server Pipelines
            </h2>
            <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
              Live multi-pipeline system — SSIM frame extraction, Whisper ASR & VLM transcription
            </p>
          </div>
          <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
            <button
              onClick={fetchAllHealth}
              className="glass-button"
              title="Refresh health status"
            >
              <RefreshCw size={16} />
            </button>
            <label className={`glass-button glass-button-primary ${uploading ? 'disabled' : ''}`}
              style={{ cursor: uploading ? 'not-allowed' : 'pointer', display: 'flex', alignItems: 'center', gap: '8px' }}
            >
              {uploading
                ? <><Loader size={16} className="spin" /> Processing...</>
                : <><Upload size={16} /> Upload Lecture Video (.mp4)</>
              }
              <input
                ref={fileInputRef}
                type="file"
                accept=".mp4"
                style={{ display: 'none' }}
                disabled={uploading}
                onChange={handleFileChange}
              />
            </label>
          </div>
        </div>
      </div>

      {/* Upload Error */}
      {uploadError && (
        <div className="glass-panel" style={{ padding: '16px 20px', marginBottom: '20px', borderColor: '#f43f5e', background: 'rgba(244,63,94,0.08)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', color: '#f87171', fontWeight: 600 }}>
            <AlertCircle size={18} /> Upload Error
          </div>
          <p style={{ fontSize: '0.85rem', color: '#fca5a5', marginTop: '6px' }}>{uploadError}</p>
        </div>
      )}

      {/* Live Job Status Card */}
      {currentJob && (
        <div className="glass-panel" style={{
          padding: '20px', marginBottom: '24px',
          borderColor: jobStatusColor(currentJob.status),
          background: `rgba(${currentJob.status === 'COMPLETE' ? '16,185,129' : currentJob.status === 'FAILED' ? '244,63,94' : '99,102,241'}, 0.07)`
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '8px' }}>
            {currentJob.status === 'COMPLETE'
              ? <CheckCircle2 size={20} color="#34d399" />
              : currentJob.status === 'FAILED'
              ? <AlertCircle size={20} color="#f87171" />
              : <Loader size={20} color="#818cf8" className="spin" />
            }
            <span style={{ fontWeight: 700, color: jobStatusColor(currentJob.status), fontSize: '1rem' }}>
              {currentJob.status}
            </span>
            {currentJob.job_id && (
              <span style={{ fontSize: '0.75rem', color: 'var(--text-dim)', fontFamily: 'var(--font-mono)' }}>
                job: {currentJob.job_id?.slice(0, 8)}...
              </span>
            )}
          </div>
          <p style={{ fontSize: '0.88rem', color: '#cbd5e1', marginBottom: '10px' }}>
            {currentJob.stage}
          </p>
          {currentJob.status === 'COMPLETE' && (
            <div style={{ fontSize: '0.85rem', color: '#e2e8f0', display: 'flex', gap: '24px', flexWrap: 'wrap' }}>
              <span><strong>Stable Board Frames:</strong> {currentJob.frame_count}</span>
              <span><strong>Board State Timestamps:</strong> {currentJob.timestamps?.length}</span>
              <span><strong>Processing Time:</strong> {currentJob.elapsed_seconds?.toFixed(1)}s</span>
            </div>
          )}
          {currentJob.status === 'FAILED' && (
            <p style={{ fontSize: '0.85rem', color: '#fca5a5' }}>{currentJob.error}</p>
          )}
        </div>
      )}

      {/* Pipeline Status Cards Grid */}
      <div className="metrics-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', marginBottom: '32px' }}>

        {/* pipeline-vision */}
        <div className="glass-panel" style={{ padding: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Eye size={22} color="var(--accent-primary)" />
              <h3 style={{ fontSize: '1.1rem', color: '#fff', fontWeight: 700 }}>pipeline-vision</h3>
            </div>
            {statusBadge(health.vision)}
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '16px' }}>
            Smartboard frame extraction using SSIM stability & Qwen2.5-VL VLM OCR
          </p>
          <div style={{ fontSize: '0.8rem', background: 'rgba(0,0,0,0.3)', padding: '12px', borderRadius: '8px', color: '#cbd5e1' }}>
            <div><strong>Port:</strong> :8001 → /api/vision/</div>
            <div style={{ marginTop: '4px' }}><strong>Active Jobs:</strong> {health.vision?.active_jobs ?? '—'}</div>
            <div style={{ marginTop: '4px' }}><strong>Total Jobs:</strong> {health.vision?.total_jobs ?? '—'}</div>
          </div>
        </div>

        {/* pipeline-audio */}
        <div className="glass-panel" style={{ padding: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Mic size={22} color="var(--accent-secondary)" />
              <h3 style={{ fontSize: '1.1rem', color: '#fff', fontWeight: 700 }}>pipeline-audio</h3>
            </div>
            {statusBadge(health.audio)}
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '16px' }}>
            FFmpeg normalization, Silero VAD, PyTorch speaker diarization & Whisper ASR
          </p>
          <div style={{ fontSize: '0.8rem', background: 'rgba(0,0,0,0.3)', padding: '12px', borderRadius: '8px', color: '#cbd5e1' }}>
            <div><strong>Port:</strong> :8000 → /api/audio/</div>
            <div style={{ marginTop: '4px' }}><strong>Status:</strong> {health.audio?.engine_status ?? '—'}</div>
          </div>
        </div>

        {/* pipeline-reasoning */}
        <div className="glass-panel" style={{ padding: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Sparkles size={22} color="var(--accent-amber)" />
              <h3 style={{ fontSize: '1.1rem', color: '#fff', fontWeight: 700 }}>pipeline-reasoning</h3>
            </div>
            {statusBadge(health.reasoning)}
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '16px' }}>
            7-agent LangGraph faculty evaluation engine
          </p>
          <div style={{ fontSize: '0.8rem', background: 'rgba(0,0,0,0.3)', padding: '12px', borderRadius: '8px', color: '#cbd5e1' }}>
            <div><strong>Port:</strong> :8002 → /api/reasoning/</div>
            <div style={{ marginTop: '4px' }}><strong>Active Evals:</strong> {health.reasoning?.active_evaluations ?? '—'}</div>
            <div style={{ marginTop: '4px' }}><strong>Total Evals:</strong> {health.reasoning?.total_evaluations ?? '—'}</div>
          </div>
        </div>

        {/* edge-apk (static — no API yet) */}
        <div className="glass-panel" style={{ padding: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Smartphone size={22} color="var(--accent-emerald)" />
              <h3 style={{ fontSize: '1.1rem', color: '#fff', fontWeight: 700 }}>edge-apk</h3>
            </div>
            <span className="badge badge-emerald">ACTIVE 📱</span>
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '16px' }}>
            Android lecture capture app running edge server endpoint
          </p>
          <div style={{ fontSize: '0.8rem', background: 'rgba(0,0,0,0.3)', padding: '12px', borderRadius: '8px', color: '#cbd5e1' }}>
            <div>Managed separately — see edge-apk module</div>
          </div>
        </div>
      </div>
    </div>
  );
};
