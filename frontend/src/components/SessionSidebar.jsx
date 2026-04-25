/**
 * SessionSidebar.jsx — Collapsible left sidebar (ChatGPT-style)
 * Lists past extraction sessions, allows loading, deleting, force-refreshing.
 * Now includes Projects and enhanced session display.
 */

import { useState, useEffect, useCallback, useRef } from 'react';
import { fetchSessions, fetchSession, deleteSession, updateSession, fetchProjects, createProject, deleteProject, renameProject } from '../api';

export default function SessionSidebar({
  activeSessionId,
  onSessionLoad,
  onNewSession,
  onForceRefresh,
  onReRunSession,
}) {
  const [sessions, setSessions] = useState([]);
  const [projects, setProjects] = useState([]);
  const [loadingId, setLoadingId] = useState(null);

  const [expandedProjects, setExpandedProjects] = useState({});
  const [addingProject, setAddingProject] = useState(false);
  const [newProjectName, setNewProjectName] = useState('');

  const [renamingSession, setRenamingSession] = useState(null);
  const [renamingProject, setRenamingProject] = useState(null);
  const [editLabel, setEditLabel] = useState('');

  const [openMenu, setOpenMenu] = useState(null); // { type: 'session'|'project', id }
  const [showMoveSubmenu, setShowMoveSubmenu] = useState(false);

  const loadData = useCallback(async () => {
    try {
      const sessRes = await fetchSessions().catch(() => []);
      const projRes = await fetchProjects().catch(() => []);
      if (Array.isArray(sessRes)) setSessions(sessRes);
      if (Array.isArray(projRes)) setProjects(projRes);
      
      // Expand all projects initially (optional)
      if (Array.isArray(projRes)) {
        const ep = {};
        projRes.forEach(p => ep[p.id] = true);
        setExpandedProjects(ep);
      }
    } catch { /* ignore */ }
  }, []);

  useEffect(() => { loadData(); }, [loadData]);

  useEffect(() => {
    window.__reloadSessions = loadData;
    return () => { delete window.__reloadSessions; };
  }, [loadData]);

  useEffect(() => {
    const handleOutsideClick = () => {
      setOpenMenu(null);
      setShowMoveSubmenu(false);
    };
    document.addEventListener('click', handleOutsideClick);
    return () => document.removeEventListener('click', handleOutsideClick);
  }, []);

  const handleClick = async (id) => {
    if (id === activeSessionId) return;
    setLoadingId(id);
    try {
      const data = await fetchSession(id);
      onSessionLoad(data);
    } catch { /* ignore */ }
    finally { setLoadingId(null); }
  };

  const handleDeleteSession = async (id) => {
    try {
      await deleteSession(id);
      setSessions((s) => s.filter((x) => x.session_id !== id));
      if (id === activeSessionId) onNewSession();
    } catch { /* ignore */ }
  };

  const fmtDate = (iso) => {
    try {
      const d = new Date(iso);
      return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) +
        ' ' + d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
    } catch { return iso; }
  };

  const truncate = (str, max = 25) =>
    str && str.length > max ? str.slice(0, max) + '…' : str;

  const toggleProject = (id) => {
    setExpandedProjects(prev => ({ ...prev, [id]: !prev[id] }));
  };

  const handleCreateProject = async (e) => {
    e.preventDefault();
    if (!newProjectName.trim()) { setAddingProject(false); return; }
    try {
      const r = await createProject(newProjectName.trim());
      if (r.success) {
        setProjects(p => [...p, r.project]);
        setExpandedProjects(prev => ({ ...prev, [r.project.id]: true }));
      }
    } catch {}
    setNewProjectName('');
    setAddingProject(false);
  };

  const submitProjectRename = async (e, id) => {
    e.preventDefault();
    if (!editLabel.trim()) { setRenamingProject(null); return; }
    try {
      const r = await renameProject(id, editLabel.trim());
      if (r.success) setProjects(p => p.map(x => x.id === id ? { ...x, name: editLabel.trim() } : x));
    } catch {}
    setRenamingProject(null);
  };

  const submitSessionRename = async (e, id) => {
    e.preventDefault();
    try {
      const newLabel = editLabel.trim() || null;
      await updateSession(id, { label: newLabel });
      setSessions(s => s.map(x => x.session_id === id ? { ...x, label: newLabel } : x));
    } catch {}
    setRenamingSession(null);
  };

  const moveSession = async (sessionId, projectId) => {
    try {
      await updateSession(sessionId, { project_id: projectId });
      setSessions(s => s.map(x => x.session_id === sessionId ? { ...x, project_id: projectId } : x));
    } catch {}
  };

  const DropdownItem = ({ children, onClick, active, onMouseEnter }) => (
    <div
      style={{
        padding: '6px 12px', cursor: 'pointer', fontSize: '0.75rem',
        background: active ? 'var(--bg-hover)' : 'transparent',
        color: 'var(--text-primary)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', whiteSpace: 'nowrap'
      }}
      onClick={onClick}
      onMouseEnter={onMouseEnter}
      onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent'; }}
      onMouseOver={(e) => { e.currentTarget.style.background = 'var(--bg-hover)'; }}
    >
      {children}
    </div>
  );

  const menuStyle = {
    position: 'absolute', right: 8, top: 24, zIndex: 1000,
    background: 'var(--bg-card)', border: '1px solid var(--border)',
    borderRadius: 'var(--radius-md)', boxShadow: 'var(--shadow-md)', minWidth: 140,
    padding: '4px 0', display: 'flex', flexDirection: 'column'
  };

  const renderSessionMenu = (s) => (
    openMenu?.type === 'session' && openMenu.id === s.session_id && (
      <div style={menuStyle} onClick={e => e.stopPropagation()}>
        <DropdownItem onClick={() => { setRenamingSession(s.session_id); setEditLabel(s.label || s.file_names?.join(', ') || ''); setOpenMenu(null); }}>✏️ Rename</DropdownItem>
        <DropdownItem onClick={() => { onForceRefresh(s.session_id); setOpenMenu(null); }}>🔄 Force Refresh</DropdownItem>
        <div style={{ position: 'relative' }} onMouseEnter={() => setShowMoveSubmenu(true)} onMouseLeave={() => setShowMoveSubmenu(false)}>
          <DropdownItem>📁 Move to Project <span style={{ fontSize: '0.6rem', marginLeft: 6 }}>▶</span></DropdownItem>
          {showMoveSubmenu && (
            <div style={{ ...menuStyle, top: 0, right: '100%', marginRight: 4 }}>
              <DropdownItem onClick={() => { moveSession(s.session_id, null); setOpenMenu(null); setShowMoveSubmenu(false); }}>- No Project -</DropdownItem>
              {projects.map(p => (
                <DropdownItem key={p.id} onClick={() => { moveSession(s.session_id, p.id); setOpenMenu(null); setShowMoveSubmenu(false); }}>
                  {truncate(p.name, 20)}
                </DropdownItem>
              ))}
            </div>
          )}
        </div>
        <div style={{ height: 1, background: 'var(--border)', margin: '4px 0' }} />
        <DropdownItem onClick={() => { handleDeleteSession(s.session_id); setOpenMenu(null); }}><span style={{ color: 'var(--error)' }}>🗑️ Delete</span></DropdownItem>
      </div>
    )
  );

  const renderProjectMenu = (p) => (
    openMenu?.type === 'project' && openMenu.id === p.id && (
      <div style={menuStyle} onClick={e => e.stopPropagation()}>
        <DropdownItem onClick={() => { setRenamingProject(p.id); setEditLabel(p.name); setOpenMenu(null); }}>✏️ Rename</DropdownItem>
        <div style={{ height: 1, background: 'var(--border)', margin: '4px 0' }} />
        <DropdownItem onClick={async () => { await deleteProject(p.id); setProjects(ps => ps.filter(x => x.id !== p.id)); setSessions(ss => ss.map(s => s.project_id === p.id ? { ...s, project_id: null } : s)); setOpenMenu(null); }}>
          <span style={{ color: 'var(--error)' }}>🗑️ Delete</span>
        </DropdownItem>
      </div>
    )
  );

  const renderSession = (s, indent = false) => {
    const isRenaming = renamingSession === s.session_id;
    const displayName = s.label || (s.file_names || []).map(n => truncate(n)).join(', ') || 'Untitled';
    
    return (
      <div
        key={s.session_id}
        className={`session-item ${s.session_id === activeSessionId ? 'session-item--active' : ''}`}
        style={{ paddingLeft: indent ? 28 : 10, position: 'relative', overflow: 'visible', alignItems: 'flex-start' }}
        onClick={() => { if (!isRenaming) handleClick(s.session_id); }}
      >
        {loadingId === s.session_id && (
          <div className="session-item__loading"><span className="spin" style={{ width: 16, height: 16, borderWidth: 2 }} /></div>
        )}

        <div className="session-item__info" style={{ width: '100%', overflow: 'hidden' }}>
          {isRenaming ? (
            <form onSubmit={(e) => submitSessionRename(e, s.session_id)} style={{ margin: 0 }}>
              <input 
                autoFocus type="text" className="input" style={{ padding: '2px 6px', fontSize: '0.75rem', height: 24, marginBottom: 2, background: 'var(--bg-root)' }}
                value={editLabel} onChange={e => setEditLabel(e.target.value)}
                onBlur={(e) => submitSessionRename(e, s.session_id)}
                onClick={e => e.stopPropagation()}
              />
            </form>
          ) : (
            <div className="session-item__files" style={{ display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
              <span title={displayName} style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{displayName}</span>
              <span style={{ fontSize: '0.65rem', color: 'var(--text-muted)', fontWeight: 400, marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                ({s.function || s.run_function || 'Tender Extraction'})
              </span>
              {(s.function === 'Document Q&A' || s.run_function === 'Document Q&A') && (s.questions?.length > 0 || s.question) && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 1, marginTop: 2 }}>
                  {(s.questions?.length > 0 ? s.questions : [s.question].filter(Boolean)).map((q, qi) => (
                    <span key={qi} title={q} style={{ fontSize: '0.65rem', color: 'var(--text-muted)', fontWeight: 400, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      "{truncate(q, 40)}"
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
          {!isRenaming && <div className="session-item__date">{fmtDate(s.created_at)}</div>}
        </div>

        {!isRenaming && (
          <div className="session-item__actions" style={{ position: 'absolute', right: 4, top: 4 }}>
            <button
              className="session-item__btn"
              onClick={(e) => { e.stopPropagation(); setOpenMenu({ type: 'session', id: s.session_id }); }}
              style={{ background: 'var(--bg-card)', borderRadius: 4, border: '1px solid var(--border)' }}
            >⋮</button>
          </div>
        )}
        {renderSessionMenu(s)}
        
        {s.session_id === activeSessionId && onReRunSession && (
          <div style={{ marginTop: 8, padding: '4px 0', width: '100%' }}>
            <button 
              className="btn btn-sm btn-full"
              onClick={(e) => { e.stopPropagation(); onReRunSession(s); }}
              style={{ padding: '4px', fontSize: '0.75rem', background: 'transparent', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
            >
              🔄 Re-run {s.function || s.run_function}
            </button>
          </div>
        )}
      </div>
    );
  };

  const unassigned = sessions.filter(s => !s.project_id);

  return (
    <div className="sb-section session-sidebar-content" style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0, marginTop: 0, borderTop: '1px solid var(--border)', paddingTop: 16, overflow: 'visible' }}>
      
      <button className="btn btn-primary btn-full session-sidebar__new" onClick={onNewSession} style={{ margin: '0 0 16px 0' }}>
        ✦ New Session
      </button>

      <div className="session-sidebar__list" style={{ padding: 0, flex: 1, overflowY: 'auto', overflowX: 'visible', paddingBottom: 60 }}>
        
        {/* PROJECTS SECTION */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6, padding: '0 4px' }}>
          <div className="sb-section-title" style={{ margin: 0 }}>📂 PROJECTS</div>
          <button className="btn-ghost" style={{ padding: '2px 6px', fontSize: '1.2rem', lineHeight: 1, cursor: 'pointer' }} onClick={() => { setAddingProject(true); setNewProjectName(''); }}>+</button>
        </div>

        {addingProject && (
          <form onSubmit={handleCreateProject} style={{ marginBottom: 12, padding: '0 8px' }}>
            <input 
              autoFocus className="input" style={{ fontSize: '0.75rem', padding: '6px 8px' }}
              placeholder="Project name..." value={newProjectName} onChange={e => setNewProjectName(e.target.value)}
              onBlur={() => { if(!newProjectName.trim()) setAddingProject(false); }}
            />
          </form>
        )}

        <div style={{ display: 'flex', flexDirection: 'column', gap: 2, marginBottom: 16 }}>
          {projects.map(p => {
            const isExpanded = !!expandedProjects[p.id];
            const pSessions = sessions.filter(s => s.project_id === p.id);
            const isRenaming = renamingProject === p.id;

            return (
              <div key={p.id}>
                <div 
                  className="session-item"
                  style={{ padding: '6px 8px', position: 'relative', overflow: 'visible', border: '1px solid transparent', cursor: 'pointer', display: 'flex', alignItems: 'center' }}
                  onClick={() => { if (!isRenaming) toggleProject(p.id); }}
                >
                  <span style={{ fontSize: '0.65rem', color: 'var(--text-muted)', width: 14, display: 'inline-block', flexShrink: 0 }}>
                    {isExpanded ? '▼' : '▶'}
                  </span>
                  <div style={{ flex: 1, fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-primary)', marginLeft: 4, minWidth: 0, overflow: 'hidden', whiteSpace: 'nowrap', textOverflow: 'ellipsis' }}>
                    {isRenaming ? (
                      <form onSubmit={(e) => submitProjectRename(e, p.id)} style={{ margin: 0 }}>
                        <input 
                          autoFocus type="text" className="input" style={{ padding: '2px 6px', fontSize: '0.75rem', height: 24, background: 'var(--bg-root)' }}
                          value={editLabel} onChange={e => setEditLabel(e.target.value)}
                          onBlur={(e) => submitProjectRename(e, p.id)}
                          onClick={e => e.stopPropagation()}
                        />
                      </form>
                    ) : truncate(p.name, 22)}
                  </div>
                  {!isRenaming && (
                    <div className="session-item__actions" style={{ position: 'absolute', right: 4 }}>
                      <button className="session-item__btn" onClick={(e) => { e.stopPropagation(); setOpenMenu({ type: 'project', id: p.id }); }} style={{ background: 'transparent' }}>⋮</button>
                    </div>
                  )}
                  {renderProjectMenu(p)}
                </div>
                
                {isExpanded && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 2, marginTop: 2, marginBottom: 6 }}>
                    {pSessions.length === 0 ? (
                      <div style={{ padding: '4px 32px', fontSize: '0.7rem', color: 'var(--text-muted)' }}>No sessions inside project</div>
                    ) : (
                      pSessions.map(s => renderSession(s, true))
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* SESSION HISTORY (UNASSIGNED) */}
        <div className="sb-section-title" style={{ marginBottom: 8, padding: '0 4px' }}>📂 SESSION HISTORY</div>
        
        {unassigned.length === 0 && projects.length === 0 && (
          <div className="session-sidebar__empty">
            No sessions yet.<br />Run an extraction to create one.
          </div>
        )}

        <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          {unassigned.map(s => renderSession(s, false))}
        </div>

      </div>
    </div>
  );
}
