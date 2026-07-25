import React, { useState } from 'react';
import { mockLectures } from '../data/mockData';
import { KatexRenderer } from '../components/KatexRenderer';
import { 
  Video, 
  Layers, 
  Clock, 
  Download, 
  Sparkles, 
  FileCode, 
  CheckCircle,
  Volume2,
  Maximize2
} from 'lucide-react';

export const LecturesView = () => {
  const [selectedLecture, setSelectedLecture] = useState(mockLectures[0]);
  const [selectedBoard, setSelectedBoard] = useState(mockLectures[0].boardStates[1]);

  return (
    <div>
      {/* Lecture Selector & Summary Header */}
      <div className="glass-panel" style={{ padding: '20px 24px', marginBottom: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '16px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '4px' }}>
              <h2 style={{ fontSize: '1.4rem', color: '#ffffff', fontWeight: 700 }}>{selectedLecture.title}</h2>
              <span className="badge badge-indigo">{selectedLecture.code}</span>
            </div>
            <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
              Faculty: <strong style={{ color: '#fff' }}>{selectedLecture.faculty}</strong> • {selectedLecture.department} • {selectedLecture.date}
            </p>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <select
              value={selectedLecture.id}
              onChange={(e) => {
                const lec = mockLectures.find(l => l.id === e.target.value);
                if (lec) {
                  setSelectedLecture(lec);
                  setSelectedBoard(lec.boardStates[0] || null);
                }
              }}
              style={{
                padding: '8px 16px',
                borderRadius: '10px',
                background: 'rgba(255, 255, 255, 0.08)',
                border: '1px solid var(--border-color)',
                color: '#fff',
                fontSize: '0.85rem',
                outline: 'none',
                cursor: 'pointer'
              }}
            >
              {mockLectures.map(l => (
                <option key={l.id} value={l.id} style={{ background: '#121826', color: '#fff' }}>
                  {l.code} — {l.title.slice(0, 30)}...
                </option>
              ))}
            </select>

            <button className="glass-button glass-button-primary">
              <Download size={16} /> Export Markdown Note
            </button>
          </div>
        </div>
      </div>

      {/* Main Grid: Video Player + SSIM Board Frame Inspector */}
      <div className="content-grid" style={{ marginBottom: '32px' }}>
        {/* Left Column: Board State Inspector & LaTeX math */}
        <div>
          {/* Active Board State Detail Card */}
          {selectedBoard ? (
            <div className="glass-panel" style={{ padding: '24px', marginBottom: '24px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <span className="badge badge-emerald">
                    <Clock size={12} /> Timestamp: {selectedBoard.timestamp}
                  </span>
                  <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                    SSIM Stability: <strong style={{ color: 'var(--accent-emerald)' }}>{selectedBoard.ssimStability}</strong>
                  </span>
                </div>
                <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)', fontFamily: 'var(--font-mono)' }}>
                  Frame State ID: {selectedBoard.id}
                </div>
              </div>

              <h3 style={{ fontSize: '1.25rem', color: '#ffffff', fontWeight: 700, marginBottom: '8px' }}>
                {selectedBoard.topic}
              </h3>
              <p style={{ fontSize: '0.9rem', color: 'var(--text-muted)', marginBottom: '20px' }}>
                {selectedBoard.description}
              </p>

              {/* Render Extracted LaTeX Equations */}
              {selectedBoard.latexEquations && selectedBoard.latexEquations.length > 0 && (
                <div style={{
                  background: 'rgba(0, 0, 0, 0.4)',
                  borderRadius: '12px',
                  padding: '16px 20px',
                  border: '1px solid var(--border-color)',
                  marginBottom: '20px'
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '0.8rem', color: 'var(--accent-primary)', marginBottom: '12px', fontWeight: 600 }}>
                    <Sparkles size={16} /> Qwen2.5-VL Extracted LaTeX Board Math:
                  </div>
                  {selectedBoard.latexEquations.map((eq, idx) => (
                    <KatexRenderer key={idx} math={eq} displayMode={true} />
                  ))}
                </div>
              )}

              {/* Synchronized Whisper Audio Transcription */}
              <div style={{
                background: 'rgba(99, 102, 241, 0.08)',
                borderRadius: '12px',
                padding: '16px 20px',
                border: '1px solid rgba(99, 102, 241, 0.2)'
              }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '0.8rem', color: 'var(--accent-secondary)', marginBottom: '8px', fontWeight: 600 }}>
                  <Volume2 size={16} /> Whisper-Turbo Synchronized Speech:
                </div>
                <p style={{ fontSize: '0.88rem', color: '#e2e8f0', italic: 'true' }}>
                  "{selectedBoard.rawTranscription}"
                </p>
              </div>
            </div>
          ) : (
            <div className="glass-panel" style={{ padding: '40px', textAlign: 'center', color: 'var(--text-muted)' }}>
              Select a board frame timestamp from the right panel to inspect OCR results.
            </div>
          )}
        </div>

        {/* Right Column: SSIM Timelines / Board States list */}
        <div>
          <div className="glass-panel" style={{ padding: '20px' }}>
            <h3 style={{ fontSize: '1.1rem', color: '#ffffff', fontWeight: 700, marginBottom: '6px' }}>
              Extracted Board States
            </h3>
            <p style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '16px' }}>
              Filtered by SSIM (&gt;0.95 stability threshold)
            </p>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              {selectedLecture.boardStates.map((board) => {
                const isSelected = selectedBoard?.id === board.id;
                return (
                  <div
                    key={board.id}
                    onClick={() => setSelectedBoard(board)}
                    style={{
                      padding: '14px 16px',
                      borderRadius: '12px',
                      background: isSelected ? 'var(--gradient-glow)' : 'rgba(255, 255, 255, 0.03)',
                      border: isSelected ? '1px solid var(--accent-primary)' : '1px solid var(--border-color)',
                      cursor: 'pointer',
                      transition: 'all 0.2s ease'
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                      <span style={{ fontSize: '0.8rem', fontWeight: 700, color: isSelected ? 'var(--accent-primary)' : '#fff' }}>
                        ⏱ {board.timestamp}
                      </span>
                      <span style={{ fontSize: '0.72rem', color: 'var(--accent-emerald)', fontFamily: 'var(--font-mono)' }}>
                        SSIM: {board.ssimStability}
                      </span>
                    </div>
                    <div style={{ fontSize: '0.85rem', fontWeight: 600, color: '#e2e8f0' }}>
                      {board.topic}
                    </div>
                    <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)', marginTop: '4px', textOverflow: 'ellipsis', overflow: 'hidden', whiteSpace: 'nowrap' }}>
                      {board.description}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
