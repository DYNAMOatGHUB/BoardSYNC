import React, { useState } from 'react';
import { Settings, Sliders, Cpu, Smartphone, Save, CheckCircle } from 'lucide-react';

export const SettingsView = () => {
  const [motionThreshold, setMotionThreshold] = useState(0.98);
  const [changeThreshold, setChangeThreshold] = useState(0.95);
  const [saved, setSaved] = useState(false);

  const handleSave = () => {
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  return (
    <div>
      <div className="glass-panel" style={{ padding: '24px', marginBottom: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <h2 style={{ fontSize: '1.4rem', color: '#ffffff', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Settings color="var(--accent-primary)" /> System Configuration
            </h2>
            <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
              Configure SSIM frame extraction parameters, GPU quantization, and Edge APK nodes
            </p>
          </div>
          <button onClick={handleSave} className="glass-button glass-button-primary">
            <Save size={16} /> {saved ? 'Saved ✅' : 'Save Parameters'}
          </button>
        </div>
      </div>

      <div className="metrics-grid" style={{ gridTemplateColumns: '1fr 1fr', marginBottom: '32px' }}>
        {/* SSIM Settings */}
        <div className="glass-panel" style={{ padding: '24px' }}>
          <h3 style={{ fontSize: '1.1rem', color: '#fff', fontWeight: 700, marginBottom: '16px', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Sliders size={18} color="var(--accent-primary)" /> SSIM Frame Filtering
          </h3>

          <div style={{ marginBottom: '20px' }}>
            <label style={{ fontSize: '0.85rem', color: '#e2e8f0', display: 'flex', justifyContent: 'space-between' }}>
              <span>Motion Threshold: <strong>{motionThreshold}</strong></span>
              <span style={{ color: 'var(--text-dim)' }}>Default: 0.98</span>
            </label>
            <input
              type="range"
              min="0.90"
              max="0.99"
              step="0.01"
              value={motionThreshold}
              onChange={(e) => setMotionThreshold(parseFloat(e.target.value))}
              style={{ width: '100%', marginTop: '8px' }}
            />
            <p style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '4px' }}>
              Filters out active writing/moving faculty frames. Higher = stricter stable state requirement.
            </p>
          </div>

          <div>
            <label style={{ fontSize: '0.85rem', color: '#e2e8f0', display: 'flex', justifyContent: 'space-between' }}>
              <span>Change Threshold: <strong>{changeThreshold}</strong></span>
              <span style={{ color: 'var(--text-dim)' }}>Default: 0.95</span>
            </label>
            <input
              type="range"
              min="0.85"
              max="0.99"
              step="0.01"
              value={changeThreshold}
              onChange={(e) => setChangeThreshold(parseFloat(e.target.value))}
              style={{ width: '100%', marginTop: '8px' }}
            />
            <p style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '4px' }}>
              Only saves frame if difference from last saved state exceeds this index.
            </p>
          </div>
        </div>

        {/* VLM Server Settings */}
        <div className="glass-panel" style={{ padding: '24px' }}>
          <h3 style={{ fontSize: '1.1rem', color: '#fff', fontWeight: 700, marginBottom: '16px', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Cpu size={18} color="var(--accent-secondary)" /> VLM Model & Quantization
          </h3>

          <div style={{ marginBottom: '16px' }}>
            <label style={{ fontSize: '0.85rem', color: '#e2e8f0', display: 'block', marginBottom: '6px' }}>
              VLM Model Target
            </label>
            <select style={{ width: '100%', padding: '10px', borderRadius: '8px', background: 'rgba(0,0,0,0.4)', border: '1px solid var(--border-color)', color: '#fff' }}>
              <option>Qwen2.5-VL-7B-Instruct (4-bit BitsAndBytes) — 8GB VRAM</option>
              <option>Qwen2.5-VL-7B-Instruct (8-bit Quantization) — 12GB VRAM</option>
            </select>
          </div>

          <div>
            <label style={{ fontSize: '0.85rem', color: '#e2e8f0', display: 'block', marginBottom: '6px' }}>
              Audio Diarization Pipeline
            </label>
            <select style={{ width: '100%', padding: '10px', borderRadius: '8px', background: 'rgba(0,0,0,0.4)', border: '1px solid var(--border-color)', color: '#fff' }}>
              <option>Silero VAD + PyTorch Speaker Diarization + Whisper-Turbo</option>
            </select>
          </div>
        </div>
      </div>
    </div>
  );
};
