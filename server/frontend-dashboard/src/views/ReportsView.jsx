import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Sparkles, Loader, AlertCircle, CheckCircle2,
  ArrowLeft, FileText, ThumbsUp, TrendingUp, BookOpen, Zap
} from 'lucide-react';
import { startEvaluation, pollEvaluation } from '../api/reasoningApi.js';

const stageColor = (status) => {
  const m = { COMPLETE: '#34d399', FAILED: '#f87171', EVALUATING: '#818cf8', BUILDING: '#fbbf24', QUEUED: '#94a3b8' };
  return m[status] || '#94a3b8';
};

const SectionCard = ({ icon: Icon, title, items, color }) => (
  <div className="glass-panel" style={{ padding: '22px' }}>
    <h4 style={{ fontSize: '0.95rem', fontWeight: 700, color, marginBottom: '14px', display: 'flex', alignItems: 'center', gap: '8px' }}>
      <Icon size={17} /> {title}
    </h4>
    <ul style={{ paddingLeft: '18px', color: '#cbd5e1', fontSize: '0.88rem', lineHeight: 1.75 }}>
      {items.map((item, i) => <li key={i}>{item}</li>)}
    </ul>
  </div>
);

export const ReportsView = () => {
  const navigate = useNavigate();

  // Metadata fields the user fills in
  const [facultyName, setFacultyName] = useState('');
  const [subject, setSubject]         = useState('');
  const [syllabus, setSyllabus]       = useState('');

  // Evaluation state
  const [evalState, setEvalState]     = useState(null);
  const [evaluating, setEvaluating]   = useState(false);
  const [evalError, setEvalError]     = useState(null);

  const visionJobId = sessionStorage.getItem('lastVisionJobId');
  const audioJobId  = sessionStorage.getItem('lastAudioJobId');
  const hasJobs     = !!visionJobId && !!audioJobId;

  const handleGenerate = async () => {
    if (!facultyName.trim() || !subject.trim()) { setEvalError('Please enter Faculty Name and Subject.'); return; }
    if (!visionJobId) { setEvalError('No vision job found. Go to Process Lecture and run the vision pipeline first.'); return; }
    if (!audioJobId)  { setEvalError('No audio job found. Go to Process Lecture and run the audio pipeline first.'); return; }

    setEvaluating(true); setEvalError(null);
    setEvalState({ status: 'QUEUED', stage: 'Submitting evaluation request…', report: null });

    try {
      const syllabusList = syllabus.split('\n').map(s => s.trim()).filter(Boolean);
      const { eval_id } = await startEvaluation({
        faculty_name:    facultyName.trim(),
        subject:         subject.trim(),
        vision_job_id:   visionJobId,
        audio_job_id:    audioJobId,
        syllabus_topics: syllabusList,
      });
      await pollEvaluation(eval_id, (ev) => setEvalState(ev), 5000);
    } catch (err) {
      setEvalError(err.message);
      setEvalState(null);
    } finally {
      setEvaluating(false);
    }
  };

  const report  = evalState?.report;
  const isDone  = evalState?.status === 'COMPLETE' && report;
  const isFail  = evalState?.status === 'FAILED';

  return (
    <div>
      {/* ── Header ── */}
      <div className="glass-panel" style={{ padding: '22px 26px', marginBottom: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
          <div>
            <h2 style={{ fontSize: '1.4rem', color: '#fff', fontWeight: 700, marginBottom: '4px' }}>Faculty Evaluation Report</h2>
            <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
              Powered by the 7-agent LangGraph reasoning pipeline (BoardSYNC Scorecard Evaluator)
            </p>
          </div>
          {hasJobs && (
            <span className="badge badge-emerald">
              <span className="pulse-dot"/> Vision + Audio Jobs Ready
            </span>
          )}
        </div>
      </div>

      {/* ── No jobs yet ── */}
      {!hasJobs && (
        <div className="glass-panel" style={{ padding: '0' }}>
          <div className="empty-state">
            <Sparkles size={48} color="var(--text-dim)" />
            <div style={{ fontWeight: 700, color: '#fff', fontSize: '1.1rem' }}>No pipeline results yet</div>
            <div style={{ fontSize: '0.88rem', color: 'var(--text-muted)', maxWidth: '420px' }}>
              To generate a report, first go to <strong style={{ color: '#fff' }}>Process Lecture</strong>, upload a video (.mp4) and audio (.wav), and wait for both pipelines to complete.
            </div>
            <button onClick={() => navigate('/process')} className="glass-button glass-button-primary">
              <ArrowLeft size={15}/> Go to Process Lecture
            </button>
          </div>
        </div>
      )}

      {/* ── Form (shown only when jobs exist) ── */}
      {hasJobs && !isDone && (
        <div className="glass-panel" style={{ padding: '26px', marginBottom: '24px' }}>
          <h3 style={{ fontSize: '1rem', fontWeight: 700, color: '#fff', marginBottom: '18px' }}>Evaluation Parameters</h3>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px', marginBottom: '16px' }}>
            <div>
              <label style={{ fontSize: '0.82rem', color: 'var(--text-muted)', display: 'block', marginBottom: '6px' }}>Faculty Name *</label>
              <input
                value={facultyName} onChange={e => setFacultyName(e.target.value)}
                placeholder="e.g. Dr. Priya Sharma"
                style={{ width: '100%', padding: '10px 14px', borderRadius: '10px', background: 'rgba(0,0,0,0.35)', border: '1px solid var(--border-color)', color: '#fff', fontSize: '0.9rem', outline: 'none' }}
              />
            </div>
            <div>
              <label style={{ fontSize: '0.82rem', color: 'var(--text-muted)', display: 'block', marginBottom: '6px' }}>Subject / Course *</label>
              <input
                value={subject} onChange={e => setSubject(e.target.value)}
                placeholder="e.g. Operating Systems (CS-401)"
                style={{ width: '100%', padding: '10px 14px', borderRadius: '10px', background: 'rgba(0,0,0,0.35)', border: '1px solid var(--border-color)', color: '#fff', fontSize: '0.9rem', outline: 'none' }}
              />
            </div>
          </div>
          <div style={{ marginBottom: '18px' }}>
            <label style={{ fontSize: '0.82rem', color: 'var(--text-muted)', display: 'block', marginBottom: '6px' }}>
              Syllabus Topics (optional, one per line)
            </label>
            <textarea
              value={syllabus} onChange={e => setSyllabus(e.target.value)}
              placeholder={"CPU Scheduling\nMemory Management\nSemaphores\nPage Replacement"}
              rows={4}
              style={{ width: '100%', padding: '10px 14px', borderRadius: '10px', background: 'rgba(0,0,0,0.35)', border: '1px solid var(--border-color)', color: '#fff', fontSize: '0.88rem', outline: 'none', resize: 'vertical', fontFamily: 'var(--font-body)', lineHeight: 1.6 }}
            />
          </div>

          <div style={{ display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' }}>
            <button onClick={handleGenerate} disabled={evaluating} className="glass-button glass-button-primary">
              {evaluating ? <><Loader size={16} className="spin"/> Evaluating…</> : <><Sparkles size={16}/> Generate Report</>}
            </button>
            <span style={{ fontSize: '0.8rem', color: 'var(--text-dim)', fontFamily: 'var(--font-mono)' }}>
              Vision Job: {visionJobId?.slice(0,8)}…
            </span>
          </div>
        </div>
      )}

      {/* ── Progress banner ── */}
      {evalState && !isDone && !isFail && (
        <div className="glass-panel" style={{ padding: '18px 22px', marginBottom: '20px', borderColor: stageColor(evalState.status) + '60', background: stageColor(evalState.status) + '0d' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '4px' }}>
            <Loader size={17} color={stageColor(evalState.status)} className="spin"/>
            <span style={{ fontWeight: 700, color: stageColor(evalState.status) }}>{evalState.status}</span>
          </div>
          <p style={{ fontSize: '0.85rem', color: '#cbd5e1' }}>{evalState.stage}</p>
        </div>
      )}

      {/* ── Error ── */}
      {(evalError || isFail) && (
        <div className="glass-panel" style={{ padding: '16px 20px', marginBottom: '20px', borderColor: '#f43f5e50', background: 'rgba(244,63,94,0.07)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: '#f87171', fontWeight: 700 }}><AlertCircle size={17}/> Error</div>
          <p style={{ fontSize: '0.85rem', color: '#fca5a5', marginTop: '6px' }}>{evalError || evalState?.error}</p>
        </div>
      )}

      {/* ── Live Report ── */}
      {isDone && (
        <div>
          {/* Re-run button */}
          <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: '16px', gap: '10px' }}>
            <button onClick={() => { setEvalState(null); setEvalError(null); }} className="glass-button">
              ← Run Again
            </button>
          </div>

          {/* Faculty header */}
          <div className="glass-panel" style={{ padding: '24px', marginBottom: '20px', background: 'rgba(16,185,129,0.06)', borderColor: '#34d39940' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '12px' }}>
              <div>
                <div style={{ fontSize: '0.78rem', color: '#34d399', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: '4px' }}>
                  ✅ Evaluation Complete
                </div>
                <h2 style={{ fontSize: '1.4rem', color: '#fff', fontWeight: 800 }}>{evalState.faculty_name || facultyName}</h2>
                <p style={{ color: 'var(--text-muted)', fontSize: '0.88rem', marginTop: '4px' }}>{subject}</p>
              </div>
              {evalState.elapsed_seconds && (
                <span style={{ fontSize: '0.8rem', color: 'var(--text-dim)', fontFamily: 'var(--font-mono)' }}>
                  Generated in {evalState.elapsed_seconds.toFixed(1)}s
                </span>
              )}
            </div>

            {report.executive_summary && (
              <div style={{ marginTop: '18px', padding: '16px 18px', background: 'rgba(0,0,0,0.25)', borderRadius: '10px', border: '1px solid var(--border-color)' }}>
                <div style={{ fontSize: '0.78rem', color: 'var(--accent-primary)', fontWeight: 700, marginBottom: '8px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <BookOpen size={14}/> EXECUTIVE SUMMARY
                </div>
                <p style={{ fontSize: '0.92rem', color: '#e2e8f0', lineHeight: 1.7 }}>{report.executive_summary}</p>
              </div>
            )}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '16px', marginBottom: '16px' }}>
            {report.strengths?.length > 0 && (
              <SectionCard icon={ThumbsUp} title="Key Strengths" items={report.strengths} color="#34d399" />
            )}
            {report.areas_for_improvement?.length > 0 && (
              <SectionCard icon={TrendingUp} title="Areas for Improvement" items={report.areas_for_improvement} color="#fbbf24" />
            )}
            {report.recommendations?.length > 0 && (
              <SectionCard icon={Zap} title="Recommendations" items={report.recommendations} color="#818cf8" />
            )}
          </div>

          {report.final_verdict && (
            <div className="glass-panel" style={{ padding: '22px', borderColor: '#6366f160', background: 'rgba(99,102,241,0.07)' }}>
              <div style={{ fontSize: '0.78rem', color: 'var(--accent-primary)', fontWeight: 700, marginBottom: '10px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <FileText size={14}/> FINAL VERDICT
              </div>
              <p style={{ fontSize: '0.95rem', color: '#e2e8f0', lineHeight: 1.75 }}>{report.final_verdict}</p>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
