import React, { useState } from 'react';
import { mockPipelineStatus } from '../data/mockData';
import { 
  Cpu, 
  Eye, 
  Mic, 
  Sparkles, 
  Smartphone, 
  Upload, 
  CheckCircle2, 
  Play, 
  RefreshCw,
  Server,
  Zap
} from 'lucide-react';

export const PipelinesView = () => {
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [pipelineOutput, setPipelineOutput] = useState(null);

  const handleSimulateUpload = () => {
    setUploading(true);
    setUploadProgress(10);
    setPipelineOutput(null);

    const interval = setInterval(() => {
      setUploadProgress((prev) => {
        if (prev >= 100) {
          clearInterval(interval);
          setUploading(false);
          setPipelineOutput({
            framesExtracted: 34,
            ssimStableStates: 4,
            audioDiarizedSpeakers: 2,
            vlmLatexExtracted: 8,
            status: "Success! smartboard_context.md generated."
          });
          return 100;
        }
        return prev + 25;
      });
    }, 600);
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
              Independent multi-pipeline system running SSIM frame extraction, Whisper ASR & VLM transcription
            </p>
          </div>
          <button onClick={handleSimulateUpload} disabled={uploading} className="glass-button glass-button-primary">
            <Upload size={16} /> {uploading ? `Processing (${uploadProgress}%)...` : 'Upload Lecture Video (.mp4)'}
          </button>
        </div>
      </div>

      {/* Simulated Upload Output Notice */}
      {pipelineOutput && (
        <div className="glass-panel" style={{ padding: '20px', marginBottom: '24px', borderColor: 'var(--accent-emerald)', background: 'rgba(16, 185, 129, 0.08)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', color: '#34d399', fontWeight: 700, fontSize: '1rem', marginBottom: '8px' }}>
            <CheckCircle2 size={20} /> {pipelineOutput.status}
          </div>
          <div style={{ fontSize: '0.85rem', color: '#e2e8f0', display: 'flex', gap: '20px', flexWrap: 'wrap' }}>
            <span><strong>Stable Board Frames:</strong> {pipelineOutput.ssimStableStates}</span>
            <span><strong>Whisper Speakers:</strong> {pipelineOutput.audioDiarizedSpeakers}</span>
            <span><strong>Extracted LaTeX Math:</strong> {pipelineOutput.vlmLatexExtracted}</span>
          </div>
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
            <span className="badge badge-emerald">ACTIVE ✅</span>
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '16px' }}>
            Smartboard frame extraction using SSIM stability & Qwen2.5-VL VLM OCR
          </p>
          <div style={{ fontSize: '0.8rem', background: 'rgba(0,0,0,0.3)', padding: '12px', borderRadius: '8px', color: '#cbd5e1' }}>
            <div><strong>VLM Model:</strong> {mockPipelineStatus.vision.engine}</div>
            <div style={{ marginTop: '4px' }}><strong>GPU VRAM:</strong> {mockPipelineStatus.vision.vramUsed}</div>
            <div style={{ marginTop: '4px' }}><strong>SSIM Motion Threshold:</strong> {mockPipelineStatus.vision.ssimThreshold}</div>
          </div>
        </div>

        {/* pipeline-audio */}
        <div className="glass-panel" style={{ padding: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Mic size={22} color="var(--accent-secondary)" />
              <h3 style={{ fontSize: '1.1rem', color: '#fff', fontWeight: 700 }}>pipeline-audio</h3>
            </div>
            <span className="badge badge-emerald">ACTIVE ✅</span>
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '16px' }}>
            FFmpeg normalization, Silero VAD, PyTorch speaker diarization & Whisper ASR
          </p>
          <div style={{ fontSize: '0.8rem', background: 'rgba(0,0,0,0.3)', padding: '12px', borderRadius: '8px', color: '#cbd5e1' }}>
            <div><strong>Engine:</strong> {mockPipelineStatus.audio.engine}</div>
            <div style={{ marginTop: '4px' }}><strong>Sample Rate:</strong> {mockPipelineStatus.audio.sampleRate}</div>
            <div style={{ marginTop: '4px' }}><strong>Latency:</strong> {mockPipelineStatus.audio.latency}</div>
          </div>
        </div>

        {/* pipeline-reasoning */}
        <div className="glass-panel" style={{ padding: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Sparkles size={22} color="var(--accent-amber)" />
              <h3 style={{ fontSize: '1.1rem', color: '#fff', fontWeight: 700 }}>pipeline-reasoning</h3>
            </div>
            <span className="badge badge-amber">READY ⚡</span>
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '16px' }}>
            Faculty report generation, topic coverage scoring & legibility evaluation
          </p>
          <div style={{ fontSize: '0.8rem', background: 'rgba(0,0,0,0.3)', padding: '12px', borderRadius: '8px', color: '#cbd5e1' }}>
            <div><strong>Evaluator:</strong> {mockPipelineStatus.reasoning.engine}</div>
            <div style={{ marginTop: '4px' }}><strong>Metrics:</strong> {mockPipelineStatus.reasoning.metricsEvaluated}</div>
          </div>
        </div>

        {/* edge-apk */}
        <div className="glass-panel" style={{ padding: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Smartphone size={22} color="var(--accent-emerald)" />
              <h3 style={{ fontSize: '1.1rem', color: '#fff', fontWeight: 700 }}>edge-apk</h3>
            </div>
            <span className="badge badge-emerald">2 NODES 📱</span>
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '16px' }}>
            Android lecture capture app running edge server endpoint
          </p>
          <div style={{ fontSize: '0.8rem', background: 'rgba(0,0,0,0.3)', padding: '12px', borderRadius: '8px', color: '#cbd5e1' }}>
            {mockPipelineStatus.edgeApk.devices.map((dev) => (
              <div key={dev.id} style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px' }}>
                <span>{dev.room} ({dev.id})</span>
                <span style={{ color: '#34d399' }}>{dev.battery}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
