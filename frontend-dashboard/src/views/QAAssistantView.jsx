import React, { useState } from 'react';
import { KatexRenderer } from '../components/KatexRenderer';
import { 
  MessageSquare, 
  Send, 
  Sparkles, 
  BookOpen, 
  Clock, 
  HelpCircle,
  Zap,
  ArrowRight
} from 'lucide-react';

export const QAAssistantView = () => {
  const [messages, setMessages] = useState([
    {
      sender: 'assistant',
      text: 'Hello! I am your BoardSYNC AI Tutor & RAG Assistant. Ask me any question about your lectures, smartboard mathematics, or kernel concepts.',
      latex: null,
      timestampRef: null
    }
  ]);
  const [input, setInput] = useState('');

  const handleSend = (questionText) => {
    const q = questionText || input;
    if (!q.trim()) return;

    const userMsg = { sender: 'user', text: q };
    setMessages((prev) => [...prev, userMsg]);
    if (!questionText) setInput('');

    setTimeout(() => {
      let reply = {
        sender: 'assistant',
        text: 'Based on the extracted board states in lecture CS-401 (02m_15s timestamp):',
        latex: '\\text{wait}(S): \\mathbf{while } S \\le 0 \\text{ do nothing}; \\quad S \\gets S - 1;',
        timestampRef: '02m_15s (Kernel Interrupt 0x80)'
      };

      if (q.toLowerCase().includes('cross entropy') || q.toLowerCase().includes('softmax')) {
        reply = {
          sender: 'assistant',
          text: 'From AI-602 (Prof. Sunita Sharma, timestamp 05m_10s), the Softmax Cross-Entropy loss derivative is:',
          latex: '\\frac{\\partial \\mathcal{L}}{\\partial z_i} = \\hat{y}_i - y_i \\implies \\hat{y}_i = \\frac{e^{z_i}}{\\sum e^{z_j}}',
          timestampRef: '05m_10s'
        };
      } else if (q.toLowerCase().includes('sjf') || q.toLowerCase().includes('scheduling')) {
        reply = {
          sender: 'assistant',
          text: 'In CS-401 (Timestamp 06m_03s), Shortest Job First (SJF) preemptive waiting time was derived as:',
          latex: 'T_{\\text{waiting}} = T_{\\text{turnaround}} - T_{\\text{burst}} \\implies \\text{Avg } T_{\\text{waiting}} = 7.33 \\text{ ms}',
          timestampRef: '06m_03s'
        };
      }

      setMessages((prev) => [...prev, reply]);
    }, 600);
  };

  return (
    <div>
      <div className="glass-panel" style={{ padding: '24px', marginBottom: '24px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div style={{ padding: '10px', background: 'var(--gradient-accent)', borderRadius: '12px', color: '#fff' }}>
            <MessageSquare size={24} />
          </div>
          <div>
            <h2 style={{ fontSize: '1.4rem', color: '#ffffff', fontWeight: 700 }}>AI Lecture Q&A Assistant</h2>
            <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
              Ask questions on board math, LaTeX equations, and lecture transcripts
            </p>
          </div>
        </div>
      </div>

      {/* Suggested Questions */}
      <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', marginBottom: '20px' }}>
        {[
          'Explain Dining Philosophers semaphore solution',
          'Derive Cross Entropy Loss & Softmax gradient',
          'Show SJF Gantt Chart average waiting time equation'
        ].map((prompt, idx) => (
          <button
            key={idx}
            onClick={() => handleSend(prompt)}
            className="glass-button"
            style={{ fontSize: '0.8rem', padding: '6px 12px' }}
          >
            <Zap size={14} color="var(--accent-amber)" /> {prompt}
          </button>
        ))}
      </div>

      {/* Chat Messages Panel */}
      <div className="glass-panel" style={{ padding: '24px', minHeight: '400px', display: 'flex', flexDirection: 'column' }}>
        <div style={{ flex: 1, overflowY: 'auto', marginBottom: '20px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
          {messages.map((msg, idx) => (
            <div
              key={idx}
              style={{
                alignSelf: msg.sender === 'user' ? 'flex-end' : 'flex-start',
                maxWidth: '80%',
                background: msg.sender === 'user' ? 'var(--gradient-accent)' : 'rgba(255, 255, 255, 0.05)',
                color: '#ffffff',
                padding: '14px 18px',
                borderRadius: msg.sender === 'user' ? '16px 16px 2px 16px' : '16px 16px 16px 2px',
                border: '1px solid var(--border-color)',
                boxShadow: msg.sender === 'user' ? '0 4px 14px rgba(99, 102, 241, 0.3)' : 'none'
              }}
            >
              <div style={{ fontSize: '0.9rem', marginBottom: msg.latex ? '8px' : '0' }}>{msg.text}</div>
              {msg.latex && <KatexRenderer math={msg.latex} displayMode={true} />}
              {msg.timestampRef && (
                <div style={{ fontSize: '0.75rem', color: 'var(--accent-emerald)', marginTop: '6px', display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <Clock size={12} /> Referenced Timestamp: {msg.timestampRef}
                </div>
              )}
            </div>
          ))}
        </div>

        {/* Input Bar */}
        <div style={{ display: 'flex', gap: '12px' }}>
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleSend()}
            placeholder="Type your question about lecture board notes..."
            style={{
              flex: 1,
              padding: '12px 16px',
              borderRadius: '12px',
              background: 'rgba(0, 0, 0, 0.4)',
              border: '1px solid var(--border-color)',
              color: '#ffffff',
              fontSize: '0.9rem',
              outline: 'none'
            }}
          />
          <button onClick={() => handleSend()} className="glass-button glass-button-primary" style={{ padding: '12px 20px' }}>
            <Send size={18} /> Send
          </button>
        </div>
      </div>
    </div>
  );
};
