import { useState, useEffect } from 'react';
import { askQuestion } from '../api';
import Markdown from '../components/Markdown.jsx';

export default function DocumentQA({ processed, activeSessionResult, liveQA, setLiveQA, onClearSession }) {
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [qaHistory, setQaHistory] = useState([]); // [{question, answer}, ...]

  // Load saved Q&A history from session
  useEffect(() => {
    const qa = activeSessionResult?.results_full?.qa
            || activeSessionResult?.results?.qa;
    
    if (Array.isArray(qa)) {
      // New format: array of {question, answer} pairs
      setQaHistory(qa);
    } else if (qa?.question && qa?.answer) {
      // Legacy format: single {question, answer}
      setQaHistory([{ question: qa.question, answer: qa.answer }]);
    } else if (qa && typeof qa === 'string') {
      // Very old format: just an answer string
      setQaHistory([{ question: '', answer: qa }]);
    } else {
      setQaHistory([]);
    }
  }, [activeSessionResult]);

  const submit = async () => {
    if (!question.trim()) return;
    setLoading(true); setError('');
    const askedQuestion = question;
    try {
      const res = await askQuestion(askedQuestion);
      if (res.success) {
        const newPair = { question: askedQuestion, answer: res.answer || 'No answer generated.' };
        setQaHistory(prev => [...prev, newPair]);
        setQuestion(''); // Clear input for next question
        if (window.__reloadSessions) window.__reloadSessions();
      }
      else setError(res.message || 'Failed to get answer.');
    } catch (e) { setError(e.message); }
    finally { setLoading(false); }
  };

  if (!processed) {
    return (
      <div style={{ maxWidth: 900 }}>
        <div className="page-head">
          <h2>💬 Document Q&A</h2>
          <p>Ask questions about your uploaded tender documents</p>
        </div>
        <div className="alert alert-warning">⚠️ Please upload and process documents first from the sidebar.</div>
      </div>
    );
  }

  return (
    <div style={{ maxWidth: 900 }}>
      <div className="page-head">
        <h2>💬 Document Q&A</h2>
        <p>Ask questions about your uploaded tender documents</p>
      </div>

      <div className="card">
        <div className="qa-row">
          <div className="field">
            <label>Your Question</label>
            <input
              className="input"
              placeholder="e.g. What are the HVAC specifications mentioned in the tender?"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && submit()}
            />
          </div>
          <button className="btn btn-primary" onClick={submit} disabled={loading || !question.trim()}>
            {loading ? <><span className="spin" style={{ width: 13, height: 13, borderWidth: 2 }} /> Analyzing…</> : '🔍 Ask'}
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error" style={{ marginTop: 14 }}>❌ {error}</div>}

      {qaHistory.length > 0 ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginTop: 18 }}>
          {qaHistory.map((pair, idx) => (
            <div key={idx} className="card" style={{ padding: 0, overflow: 'hidden' }}>
              {pair.question && (
                <div style={{
                  padding: '12px 20px',
                  background: 'rgba(99,102,241,0.06)',
                  borderBottom: '1px solid var(--border)',
                  fontSize: '0.9rem',
                  fontWeight: 600,
                  color: 'var(--text-primary)',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                }}>
                  <span style={{ fontSize: '0.9rem', color: 'var(--text-secondary)' }}>Question {idx + 1}.</span>
                  {pair.question}
                </div>
              )}
              <div style={{ padding: '16px 20px' }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
                  <h3 style={{ fontSize: '0.9rem', margin: 0, display: 'flex', alignItems: 'center', gap: 6 }}>
                    📝 Answer
                  </h3>
                  <span className="badge badge-accent" style={{ fontSize: '0.65rem' }}>AI Generated</span>
                </div>
                <Markdown>{pair.answer}</Markdown>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="card" style={{ marginTop: 18, padding: '40px 20px', textAlign: 'center', color: 'var(--text-muted)' }}>
          Ask a question to see answers here
        </div>
      )}
    </div>
  );
}
