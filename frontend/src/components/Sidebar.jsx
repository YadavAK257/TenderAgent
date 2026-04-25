import { useState, useRef, useEffect } from 'react';export default function Sidebar({
  mode, setMode, files, setFiles,
  onUpload, onProcess, processing, processed,
  theme, toggleTheme,
  sidebarOpen, setSidebarOpen,
  children
}) {
  const inputRef = useRef(null);
  const [drag, setDrag] = useState(false);

  const [sidebarWidth, setSidebarWidth] = useState(() => {
    return parseInt(localStorage.getItem('sidebarWidth')) || 300;
  });

  useEffect(() => {
    document.documentElement.style.setProperty('--sidebar-w', `${sidebarWidth}px`);
    localStorage.setItem('sidebarWidth', sidebarWidth);
  }, [sidebarWidth]);

  const handleDrag = (eMouseDown) => {
    eMouseDown.preventDefault();
    const startX = eMouseDown.clientX;
    const startWidth = sidebarWidth;

    const handleMouseMove = (eMouseMove) => {
      let newWidth = startWidth + (eMouseMove.clientX - startX);
      if (newWidth < 180) newWidth = 180;
      if (newWidth > 400) newWidth = 400;
      setSidebarWidth(newWidth);
    };

    const handleMouseUp = () => {
      document.body.classList.remove('is-resizing');
      document.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseup', handleMouseUp);
    };

    document.body.classList.add('is-resizing');
    document.addEventListener('mousemove', handleMouseMove);
    document.addEventListener('mouseup', handleMouseUp);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDrag(false);
    const ok = Array.from(e.dataTransfer.files).filter((f) =>
      /\.(pdf|xlsx|xls)$/i.test(f.name)
    );
    if (ok.length) setFiles((p) => [...p, ...ok]);
  };

  const handlePick = (e) => {
    const sel = Array.from(e.target.files);
    if (sel.length) setFiles((p) => [...p, ...sel]);
    e.target.value = '';
  };

  const rm = (i) => setFiles((p) => p.filter((_, idx) => idx !== i));

  const fmt = (b) =>
    b < 1024 ? `${b} B` : b < 1048576 ? `${(b / 1024).toFixed(1)} KB` : `${(b / 1048576).toFixed(1)} MB`;

  const go = async () => {
    if (!files.length) return;
    await onUpload(files);
    await onProcess();
  };

  return (
    <>
      <button
        className="session-toggle-btn"
        onClick={() => setSidebarOpen((o) => !o)}
        title={sidebarOpen ? 'Collapse sidebar' : 'Expand sidebar'}
      >
        {sidebarOpen ? '◀' : '▶'}
        {!sidebarOpen && <span className="session-toggle-label">Sidebar</span>}
      </button>

      <aside className={`sidebar ${sidebarOpen ? '' : 'sidebar--closed'}`}>
        {/* Resize handle */}
        {sidebarOpen && (
          <div
            onMouseDown={handleDrag}
            onMouseEnter={e => e.currentTarget.style.backgroundColor = 'var(--accent-light)'}
            onMouseLeave={e => e.currentTarget.style.backgroundColor = 'transparent'}
            style={{
              position: 'absolute',
              top: 0,
              right: -2,
              width: '4px',
              height: '100%',
              cursor: 'col-resize',
              backgroundColor: 'transparent',
              zIndex: 100,
              transition: 'background-color 0.2s',
            }}
          />
        )}

        {/* Brand */}
      <div className="sidebar-brand">
        <img src="/src/assets/logo.jpeg" alt="Anukool Logo" className="brand-logo" />
        <div>
          <h1>Tender Bidding System</h1>
        </div>
      </div>

      {/* Theme toggle */}
      <button className="theme-btn" onClick={toggleTheme}>
        {theme === 'light' ? '🌙 Dark Mode' : '☀️ Light Mode'}
      </button>

      {/* Operation */}
      <div className="sb-section">
        <div className="sb-section-title">Operation</div>
        <div className="mode-list">
          <button className={`mode-btn ${mode === 'qa' ? 'active' : ''}`} onClick={() => setMode('qa')}>
            <span className="mode-ic">💬</span> Document Q&A
          </button>
          <button className={`mode-btn ${mode === 'extraction' ? 'active' : ''}`} onClick={() => setMode('extraction')}>
            <span className="mode-ic">📄</span> Tender Extraction
          </button>
        </div>
      </div>

      {/* Upload */}
      <div className="sb-section">
        <div className="sb-section-title">Upload Files</div>
        <div
          className={`uploader ${drag ? 'drag' : ''}`}
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={handleDrop}
        >
          <div className="up-icon">📁</div>
          <p>Drop files or <strong>browse</strong></p>
          <p style={{ fontSize: '0.68rem', marginTop: 2, color: 'var(--text-muted)' }}>PDF, XLSX, XLS</p>
          <input type="file" ref={inputRef} onChange={handlePick} accept=".pdf,.xlsx,.xls" multiple />
        </div>

        {files.length > 0 && (
          <div className="file-list">
            {files.map((f, i) => (
              <div className="file-chip" key={i}>
                <span>📎</span>
                <span className="fc-name">{f.name}</span>
                <span className="fc-size">{fmt(f.size)}</span>
                <button className="fc-rm" onClick={() => rm(i)}>×</button>
              </div>
            ))}
          </div>
        )}

        <button
          className="btn btn-primary btn-full"
          style={{ marginTop: 6 }}
          disabled={!files.length || processing}
          onClick={go}
        >
          {processing ? (
            <><span className="spin" style={{ width: 14, height: 14, borderWidth: 2 }} /> Processing…</>
          ) : processed ? '✅ Re-Process' : '🚀 Process Documents'}
        </button>
      </div>

      {children}
    </aside>
    </>
  );
}
