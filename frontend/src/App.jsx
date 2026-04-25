import { useState, useEffect } from 'react';
import Sidebar from './components/Sidebar.jsx';
import SessionSidebar from './components/SessionSidebar.jsx';
import DocumentQA from './pages/DocumentQA.jsx';
import TenderExtraction from './pages/TenderExtraction.jsx';
import { 
  uploadFiles, processDocuments, healthCheck, fetchSession,
  touchSession, checkSessionFiles, extractTender, extractBoq
} from './api';

export default function App() {
  const [mode, setMode] = useState('qa');
  const [files, setFiles] = useState([]);
  const [processing, setProcessing] = useState(false);
  const [processed, setProcessed] = useState(false);
  const [msg, setMsg] = useState(null);
  const [ready, setReady] = useState(false);

  // Session history state
  const [activeSessionId, setActiveSessionId] = useState(null);
  const [activeSessionResult, setActiveSessionResult] = useState(null);
  const [liveExtractionResult, setLiveExtractionResult] = useState({});
  const [sidebarOpen, setSidebarOpen] = useState(true);

  // Theme
  const [theme, setTheme] = useState(() => {
    return localStorage.getItem('tender-theme') || 'light';
  });

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('tender-theme', theme);
  }, [theme]);

  const toggleTheme = () => setTheme((t) => (t === 'light' ? 'dark' : 'light'));

  const [smtpConfig, setSmtpConfig] = useState({
    smtp_host: 'smtp.gmail.com',
    smtp_port: 587,
    sender_email: 'a77426571@gmail.com',
    sender_password: 'gmfz vsbw ojgs bkfe',
  });

  // Backend health
  useEffect(() => {
    let tries = 0;
    const poll = async () => {
      try {
        const r = await healthCheck();
        if (r.status === 'ok') { setReady(true); return; }
      } catch { /* ignore */ }
      if (++tries < 30) setTimeout(poll, 2000);
    };
    poll();
  }, []);

  const handleUpload = async (fileList) => {
    // Clear live results when new files are uploaded
    setActiveSessionResult(null);
    setLiveExtractionResult({});
    setActiveSessionId(null);

    try {
      const r = await uploadFiles(fileList);
      if (!r.success) { setMsg({ t: 'error', text: r.message }); return false; }

      // If cache hit, load that session directly
      if (r.from_cache && r.session) {
        setMsg({ t: 'success', text: 'Loaded from cache — same files were already processed!' });
        setActiveSessionId(r.session.session_id);
        setActiveSessionResult(r.session);
        setLiveExtractionResult({});
        setProcessed(true);
        if (window.__reloadSessions) window.__reloadSessions();
        return true;
      }

      setMsg({ t: 'success', text: r.message });
      return true;
    } catch (e) { setMsg({ t: 'error', text: e.message }); return false; }
  };

  const handleProcess = async () => {
    setActiveSessionResult(null);
    setLiveExtractionResult({});
    setProcessing(true); setMsg(null);
    try {
      const r = await processDocuments();
      if (r.success) {
        setProcessed(true);
        setMsg({ t: 'success', text: r.message });
        // Reload session list after processing (extract/extract_boq will save sessions)
      }
      else setMsg({ t: 'error', text: r.message });
    } catch (e) { setMsg({ t: 'error', text: e.message }); }
    finally { setProcessing(false); }
  };

  // Session sidebar handlers
  const handleSessionLoad = async (sessionData) => {
    setActiveSessionId(sessionData.session_id);
    setActiveSessionResult(sessionData);
    setLiveExtractionResult({});
    setProcessed(true);
    setMsg({ t: 'success', text: `Loaded session from ${new Date(sessionData.created_at).toLocaleString()}` });
    try { await touchSession(sessionData.session_id); } catch(e){}
  };

  const handleReRunSession = async (s) => {
    try {
      const res = await checkSessionFiles(s.session_id);
      if (res.match) {
        setMsg({ t: 'success', text: `Re-running ${s.run_function || s.function} execution...` });
        setActiveSessionResult(null);
        setLiveExtractionResult({});
        setProcessing(true);
        
        let apiCall = null;
        const funcName = s.run_function || s.function;
        
        if (funcName === "Full Tender Summary") {
          setMode('extraction');
          apiCall = extractTender(true);
        } else if (funcName === "Email Parsing" || funcName === "BOQ") {
          setMode('extraction');
          apiCall = extractBoq(true);
        } else if (funcName === "Document Q&A") {
          setMode('qa');
          setMsg({ t: 'warning', text: 'Please use the Document Q&A tab to ask your new question.' });
          setProcessing(false);
          return;
        }

        if (apiCall) {
          const result = await apiCall;
          if (result.success !== false) {
            setMsg({ t: 'success', text: `Successfully re-ran ${funcName}` });
            if (funcName === "Full Tender Summary") {
              setLiveExtractionResult(prev => ({ ...prev, full_tender: result.result || '' }));
            } else if (funcName === "Email Parsing" || funcName === "BOQ") {
              setLiveExtractionResult(prev => ({ ...prev, email_parsing: result }));
            }
            if (window.__reloadSessions) window.__reloadSessions();
          } else {
            setMsg({ t: 'error', text: result.message || 'Extraction failed' });
          }
        }
        setProcessing(false);
      } else {
        setMsg({ t: 'warning', text: 'Please re-upload the original files to re-run this extraction.' });
      }
    } catch (e) {
      setMsg({ t: 'error', text: e.message });
      setProcessing(false);
    }
  };

  const handleNewSession = () => {
    setActiveSessionId(null);
    setActiveSessionResult(null);
    setLiveExtractionResult({});
    setProcessed(false);
    setFiles([]);
    setMsg(null);
  };

  const handleForceRefresh = async (sessionId) => {
    // Load session to get file names, then trigger upload with force
    try {
      await fetchSession(sessionId);
      setMsg({ t: 'success', text: `Force re-processing session…` });
      // We can't re-upload the same files since we don't have the File objects,
      // but set the UI so the user knows to re-upload with force
      setActiveSessionId(null);
      setActiveSessionResult(null);
      setLiveExtractionResult({});
      setMsg({ t: 'warning', text: 'Please re-upload the files. Processing will skip cache.' });
    } catch (e) {
      setMsg({ t: 'error', text: e.message });
    }
  };

  // Sidebar state handled by React directly instead of MutationObserver
  
  return (
    <div className={`app-layout ${sidebarOpen ? 'app-layout--sidebar-open' : 'app-layout--sidebar-closed'}`}>
      <Sidebar
        mode={mode} setMode={setMode}
        files={files} setFiles={setFiles}
        onUpload={handleUpload} onProcess={handleProcess}
        processing={processing} processed={processed}
        smtpConfig={smtpConfig} setSmtpConfig={setSmtpConfig}
        theme={theme} toggleTheme={toggleTheme}
        sidebarOpen={sidebarOpen} setSidebarOpen={setSidebarOpen}
      >
        <SessionSidebar
          activeSessionId={activeSessionId}
          onSessionLoad={handleSessionLoad}
          onNewSession={handleNewSession}
          onForceRefresh={handleForceRefresh}
          onReRunSession={handleReRunSession}
        />
      </Sidebar>

      <main className="main-content">
        {!ready && (
          <div className="alert alert-warning" style={{ marginBottom: 16 }}>
            ⏳ Connecting to backend server… Make sure the Node.js server is running on port 5000.
          </div>
        )}

        {msg && (
          <div className={`alert alert-${msg.t}`} style={{ marginBottom: 16 }}>
            {msg.t === 'success' ? '✅' : msg.t === 'warning' ? '⚠️' : '❌'} {msg.text}
          </div>
        )}

        {mode === 'qa' && (
          <DocumentQA
            processed={processed}
            activeSessionResult={activeSessionResult}
            liveQA={liveExtractionResult.qa}
            setLiveQA={(qa) => setLiveExtractionResult(p => ({ ...p, qa }))}
            onClearSession={() => setActiveSessionResult(null)}
          />
        )}
        {mode === 'extraction' && (
          <TenderExtraction
            processed={processed}
            smtpConfig={smtpConfig}
            activeSessionResult={activeSessionResult}
            liveExtractionResult={liveExtractionResult}
            setLiveExtractionResult={setLiveExtractionResult}
            onClearSession={() => setActiveSessionResult(null)}
          />
        )}
      </main>
    </div>
  );
}
