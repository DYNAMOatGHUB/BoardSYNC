import React, { useState, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  FileVideo, Mic, Upload, CheckCircle2, AlertCircle,
  Loader, ArrowRight, Eye, Volume2, Clock, Layers,
  FileText, ChevronDown, ChevronUp
} from 'lucide-react';
import { uploadVideoForProcessing, pollVisionJob } from '../api/visionApi.js';
import { uploadAudioForProcessing, pollAudioJob } from '../api/audioApi.js';

const POLL_INTERVAL = 3000;

const statusColor = (status) => {
  const map = { COMPLETE: '#34d399', FAILED: '#f87171', ANALYZING: '#818cf8', EXTRACTING: '#fbbf24', QUEUED: '#94a3b8', UPLOADING: '#06b6d4' };
  return map[status] || '#94a3b8';
};

const ProgressStep = ({ number, title, desc, active, done, error }) => (
  <div style={{ display: 'flex', gap: '14px', alignItems: 'flex-start' }}>
    <div className={`step-circle ${done ? 'done' : !active ? 'idle' : ''}`}>
      {done ? <CheckCircle2 size={18} /> : number}
    </div>
    <div style={{ paddingTop: '4px' }}>
      <div style={{ fontWeight: 700, color: done ? '#34d399' : active ? '#fff' : 'var(--text-dim)', fontSize: '0.95rem' }}>{title}</div>
      <div style={{ fontSize: '0.82rem', color: error ? '#f87171' : 'var(--text-muted)', marginTop: '2px' }}>{error || desc}</div>
    </div>
  </div>
);

const JobStatusBanner = ({ job, label }) => {
  if (!job) return null;
  const color = statusColor(job.status || job.pipeline_status);
  const isDone = job.status === 'COMPLETE' || job.pipeline_status === 'COMPLETE';
  const isFail = job.status === 'FAILED' || job.pipeline_status === 'FAILED';
  return (
    <div style={{ padding: '14px 18px', borderRadius: '12px', border: `1px solid ${color}40`, background: `${color}0d`, marginTop: '14px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '4px' }}>
        {isDone ? <CheckCircle2 size={17} color={color} /> : isFail ? <AlertCircle size={17} color={color} /> : <Loader size={17} color={color} className="spin" />}
        <span style={{ fontWeight: 700, color, fontSize: '0.9rem' }}>{label}: {job.status || job.pipeline_status}</span>
        {job.job_id && <span style={{ fontSize: '0.72rem', fontFamily: 'var(--font-mono)', color: 'var(--text-dim)' }}>{job.job_id.slice(0,8)}...</span>}
      </div>
      <div style={{ fontSize: '0.82rem', color: '#cbd5e1' }}>{job.stage || job.whisper_status || ''}</div>
      {isDone && job.frame_count !== undefined && (
        <div style={{ marginTop: '8px', fontSize: '0.82rem', color: '#e2e8f0', display: 'flex', gap: '18px', flexWrap: 'wrap' }}>
          <span>Stable frames extracted: <strong>{job.frame_count}</strong></span>
          <span>Board timestamps: <strong>{job.timestamps?.length ?? 0}</strong></span>
          {job.elapsed_seconds && <span>Time: <strong>{job.elapsed_seconds.toFixed(1)}s</strong></span>}
        </div>
      )}
      {isFail && job.error && <div style={{ fontSize: '0.82rem', color: '#fca5a5', marginTop: '6px' }}>{job.error}</div>}
    </div>
  );
};

const TranscriptViewer = ({ title, icon: Icon, content, color }) => {
  const [open, setOpen] = useState(false);
  if (!content) return null;
  return (
    <div className="glass-panel" style={{ padding: '20px', marginTop: '16px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer' }} onClick={() => setOpen(o => !o)}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 700, color: '#fff', fontSize: '0.95rem' }}>
          <Icon size={17} color={color} /> {title}
        </div>
        {open ? <ChevronUp size={16} color="var(--text-muted)" /> : <ChevronDown size={16} color="var(--text-muted)" />}
      </div>
      {open && <div className="transcript-box" style={{ marginTop: '14px' }}>{content}</div>}
    </div>
  );
};

export const ProcessLectureView = () => {
  const navigate = useNavigate();

  // ── Vision state ──
  const [visionJob, setVisionJob]     = useState(null);
  const [visionDone, setVisionDone]   = useState(false);
  const [visionErr, setVisionErr]     = useState(null);
  const [visionBusy, setVisionBusy]   = useState(false);
  const [transcript, setTranscript]   = useState(null);
  const videoRef = useRef(null);

  // ── Audio state ──
  const [audioResult, setAudioResult] = useState(null);
  const [audioDone, setAudioDone]     = useState(false);
  const [audioErr, setAudioErr]       = useState(null);
  const [audioBusy, setAudioBusy]     = useState(false);
  const audioRef = useRef(null);

  // ── Both done? ──
  const bothDone = visionDone && audioDone;

  // ──────────────────────────────────────────
  // Step 1: Vision pipeline
  // ──────────────────────────────────────────
  const handleVideoUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.mp4')) { setVisionErr('Only .mp4 files are accepted.'); return; }
    setVisionBusy(true); setVisionErr(null); setVisionDone(false); setVisionJob({ status: 'UPLOADING', stage: `Uploading ${file.name} (${(file.size/1024/1024).toFixed(1)} MB)…` });
    try {
      const { job_id } = await uploadVideoForProcessing(file);
      setVisionJob({ status: 'QUEUED', stage: 'Queued — pipeline starting…', job_id });
      await pollVisionJob(job_id, (j) => {
        setVisionJob(j);
        if (j.status === 'COMPLETE') {
          sessionStorage.setItem('lastVisionJobId', job_id);
          setTranscript(j.transcript_md || null);
          setVisionDone(true);
        }
        if (j.status === 'FAILED') setVisionErr(j.error);
      }, POLL_INTERVAL);
    } catch (err) { setVisionErr(err.message); }
    finally { setVisionBusy(false); if (videoRef.current) videoRef.current.value = ''; }
  };

  // ──────────────────────────────────────────
  // Step 2: Audio pipeline
  // ──────────────────────────────────────────
  const handleAudioUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const ext = file.name.toLowerCase();
    if (!/\.(wav|mp3|m4a|flac|ogg|zip)$/.test(ext)) { setAudioErr('Accepted: .wav, .mp3, .m4a, .flac, .ogg or .zip'); return; }
    setAudioBusy(true); setAudioErr(null); setAudioDone(false);
    setAudioResult({ pipeline_status: 'PROCESSING', whisper_status: `Uploading ${file.name}…` });
    try {
      const { job_id } = await uploadAudioForProcessing(file);
      setAudioResult({ pipeline_status: 'QUEUED', whisper_status: 'Queued — transcription starting…', job_id });
      const job = await pollAudioJob(job_id, (j) => {
        setAudioResult({ ...(j.pipeline_output || {}), pipeline_status: j.status, whisper_status: j.stage, job_id });
      });
      if (job.status === 'FAILED') throw new Error(job.error || 'Audio pipeline failed');
      const out = job.pipeline_output || {};
      sessionStorage.setItem('lastAudioJobId', job_id);
      sessionStorage.setItem('lastAudioTranscript', out.tagged_transcript_markdown || '');
      sessionStorage.setItem('lastAudioFile', file.name);
      setAudioResult({ ...out, pipeline_status: 'COMPLETE', job_id });
      setAudioDone(true);
    } catch (err) {
      setAudioErr(err.message);
      setAudioResult({ pipeline_status: 'FAILED', whisper_status: err.message });
    }
    finally { setAudioBusy(false); if (audioRef.current) audioRef.current.value = ''; }
  };

  return (
    <div>
      {/* Header */}
      <div className="glass-panel" style={{ padding: '22px 26px', marginBottom: '26px' }}>
        <h2 style={{ fontSize: '1.4rem', color: '#fff', fontWeight: 700, marginBottom: '4px' }}>Process Lecture</h2>
        <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
          Run both the vision (smartboard) and audio pipelines, then generate a faculty evaluation report.
        </p>
      </div>

      <div className="content-grid" style={{ gridTemplateColumns: '1fr 1fr', alignItems: 'start' }}>

        {/* ── Step 1: Vision ── */}
        <div className="glass-panel" style={{ padding: '26px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '20px' }}>
            <div className="step-circle">{visionDone ? <CheckCircle2 size={18}/> : '1'}</div>
            <div>
              <div style={{ fontWeight: 700, color: '#fff', fontSize: '1rem' }}>Vision Pipeline</div>
              <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>SSIM frame extraction → Qwen2.5-VL OCR</div>
            </div>
          </div>

          <label className={`glass-button glass-button-primary ${visionBusy ? '' : ''}`}
            style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: visionBusy ? 'not-allowed' : 'pointer', opacity: visionBusy ? 0.7 : 1, marginBottom: '6px', width: 'fit-content' }}>
            {visionBusy ? <Loader size={16} className="spin"/> : <FileVideo size={16}/>}
            {visionBusy ? 'Processing…' : visionDone ? 'Re-upload Video' : 'Upload Lecture Video (.mp4)'}
            <input ref={videoRef} type="file" accept=".mp4" style={{ display: 'none' }} disabled={visionBusy} onChange={handleVideoUpload} />
          </label>
          {visionErr && <div style={{ fontSize: '0.82rem', color: '#f87171', marginTop: '8px', display: 'flex', alignItems: 'center', gap: '6px' }}><AlertCircle size={14}/>{visionErr}</div>}

          <JobStatusBanner job={visionJob} label="Vision Job" />

          <TranscriptViewer title="Smartboard Transcript (Markdown)" icon={Eye} content={transcript} color="var(--accent-primary)" />
        </div>

        {/* ── Step 2: Audio ── */}
        <div className="glass-panel" style={{ padding: '26px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '20px' }}>
            <div className={`step-circle ${audioDone ? 'done' : ''}`}>{audioDone ? <CheckCircle2 size={18}/> : '2'}</div>
            <div>
              <div style={{ fontWeight: 700, color: '#fff', fontSize: '1rem' }}>Audio Pipeline</div>
              <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>FFmpeg → Silero VAD → Whisper ASR</div>
            </div>
          </div>

          <label className="glass-button glass-button-primary"
            style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: audioBusy ? 'not-allowed' : 'pointer', opacity: audioBusy ? 0.7 : 1, marginBottom: '6px', width: 'fit-content' }}>
            {audioBusy ? <Loader size={16} className="spin"/> : <Mic size={16}/>}
            {audioBusy ? 'Processing…' : audioDone ? 'Re-upload Audio' : 'Upload Audio (.wav / .mp3 / .zip)'}
            <input ref={audioRef} type="file" accept=".wav,.mp3,.m4a,.flac,.ogg,.zip" style={{ display: 'none' }} disabled={audioBusy} onChange={handleAudioUpload} />
          </label>
          {audioErr && <div style={{ fontSize: '0.82rem', color: '#f87171', marginTop: '8px', display: 'flex', alignItems: 'center', gap: '6px' }}><AlertCircle size={14}/>{audioErr}</div>}

          <JobStatusBanner job={audioResult} label="Audio Pipeline" />

          <TranscriptViewer title="Speaker-Diarized Transcript (Markdown)" icon={Volume2} content={audioResult?.tagged_transcript_markdown} color="var(--accent-emerald)" />
        </div>
      </div>

      {/* ── Both done → go to reports ── */}
      {bothDone && (
        <div className="glass-panel" style={{ padding: '24px', marginTop: '24px', borderColor: '#34d399', background: 'rgba(16,185,129,0.06)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '16px' }}>
          <div>
            <div style={{ fontWeight: 700, color: '#34d399', fontSize: '1.05rem', display: 'flex', alignItems: 'center', gap: '8px' }}>
              <CheckCircle2 size={20}/> Both pipelines complete!
            </div>
            <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginTop: '4px' }}>
              Now generate a faculty evaluation report using the reasoning pipeline.
            </p>
          </div>
          <button onClick={() => navigate('/reports')} className="glass-button glass-button-primary">
            Generate Evaluation Report <ArrowRight size={15}/>
          </button>
        </div>
      )}

      {/* ── Pipeline info cards ── */}
      <div className="metrics-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', marginTop: '24px' }}>
        <div className="glass-panel" style={{ padding: '18px 20px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
            <Eye size={16} color="var(--accent-primary)"/> <span style={{ fontWeight: 600, color: '#fff' }}>What vision extracts</span>
          </div>
          <ul style={{ fontSize: '0.82rem', color: 'var(--text-muted)', paddingLeft: '18px', lineHeight: 1.7 }}>
            <li>Stable smartboard frames via SSIM ≥ 0.98</li>
            <li>Board content (text, equations) via Qwen2.5-VL</li>
            <li>Per-frame timestamps and Markdown transcript</li>
          </ul>
        </div>
        <div className="glass-panel" style={{ padding: '18px 20px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
            <Mic size={16} color="var(--accent-emerald)"/> <span style={{ fontWeight: 600, color: '#fff' }}>What audio extracts</span>
          </div>
          <ul style={{ fontSize: '0.82rem', color: 'var(--text-muted)', paddingLeft: '18px', lineHeight: 1.7 }}>
            <li>16kHz audio normalization via pydub + FFmpeg</li>
            <li>Speaker diarization via PyAnnote 3.1</li>
            <li>ASR transcription via Whisper large-v3-turbo</li>
          </ul>
        </div>
      </div>
    </div>
  );
};
