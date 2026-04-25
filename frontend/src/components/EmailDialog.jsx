import { useState, useRef } from 'react';
import { sendEmail, addVendor, removeVendor } from '../api';
import Markdown from './Markdown.jsx';

export default function EmailDialog({ category, emailData, specs, smtpConfig, techSpecPdf, vendors = [], make, productType, onVendorAdded, onClose }) {
  // Pre-populate To field with vendor emails
  const vendorEmails = vendors.map(v => v.email).filter(Boolean);
  const [to, setTo] = useState(vendorEmails.join(', '));
  const [cc, setCc] = useState('');
  const [subject, setSubject] = useState(emailData?.subject || `Quotation Request – ${category}`);

  const [sending, setSending] = useState(false);
  const [result, setResult] = useState(null);
  const [showPreview, setShowPreview] = useState(false);

  // Add new vendor state
  const [newVendorName, setNewVendorName] = useState('');
  const [newVendorEmail, setNewVendorEmail] = useState('');
  const [newVendorProductTypes, setNewVendorProductTypes] = useState('');
  const [addingVendor, setAddingVendor] = useState(false);
  const [addVendorMsg, setAddVendorMsg] = useState(null);

  const currentBody = emailData?.body || '';
  const iframeRef = useRef(null);

  const send = async () => {
    if (!smtpConfig?.sender_email || !smtpConfig?.sender_password)
      return setResult({ success: false, message: '⚠️ Configure Sender Email & Password in sidebar first.' });
    if (!to.trim())
      return setResult({ success: false, message: '⚠️ Enter at least one recipient email.' });

    let finalBody = currentBody;
    try {
      if (iframeRef.current && iframeRef.current.contentWindow) {
        finalBody = iframeRef.current.contentWindow.document.documentElement.outerHTML;
      }
    } catch(e) {
      console.warn('Could not extract edited HTML due to iframe restriction', e);
    }

    setSending(true); setResult(null);
    try {
      const toList = to.split(',').map(s => s.trim()).filter(Boolean);
      const ccList = cc.trim() ? cc.split(',').map(s => s.trim()).filter(Boolean) : null;
      const attachments = (techSpecPdf && techSpecPdf.base64)
        ? [{ base64: techSpecPdf.base64, filename: techSpecPdf.filename, mimetype: techSpecPdf.mimetype }]
        : undefined;

      const r = await sendEmail({
        to_emails: toList,
        cc_emails: ccList,
        subject,
        body: finalBody,
        smtp: smtpConfig,
        attachments,
      });
      setResult(r);
    } catch (e) {
      setResult({ success: false, message: e.message });
    } finally {
      setSending(false);
    }
  };

  const handleAddVendor = async () => {
    if (!newVendorName.trim() || !newVendorEmail.trim()) {
      setAddVendorMsg({ success: false, message: 'Both name and email are required.' });
      return;
    }
    // Basic email validation
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(newVendorEmail.trim())) {
      setAddVendorMsg({ success: false, message: 'Invalid email format.' });
      return;
    }

    const vendorMake = make || category;
    const vendorProductTypes = newVendorProductTypes.trim() 
      ? newVendorProductTypes.split(',').map(pt => pt.trim()).filter(Boolean)
      : [productType || 'General'].filter(Boolean);
    
    console.log(`[EmailDialog] Adding vendor: make=${vendorMake}, productTypes=${vendorProductTypes.join(', ')}, email=${newVendorEmail.trim()}, vendorName=${newVendorName.trim()}`);
    setAddingVendor(true);
    setAddVendorMsg(null);
    try {
      const r = await addVendor(vendorMake, vendorProductTypes, newVendorEmail.trim(), newVendorName.trim());
      if (r.success) {
        // Append to To field
        const currentTo = to.trim();
        const newEmail = newVendorEmail.trim().toLowerCase();
        if (currentTo) {
          setTo(currentTo + ', ' + newEmail);
        } else {
          setTo(newEmail);
        }
        setAddVendorMsg({ success: true, message: `✅ ${newVendorName.trim()} added & saved` });
        setNewVendorName('');
        setNewVendorEmail('');
        setNewVendorProductTypes('');
        if (onVendorAdded) onVendorAdded();
      } else {
        setAddVendorMsg({ success: false, message: r.message || 'Failed to add vendor' });
      }
    } catch (e) {
      setAddVendorMsg({ success: false, message: e.message });
    } finally {
      setAddingVendor(false);
    }
  };

  const handleRemoveVendor = async (vendorId, vendorEmail) => {
    try {
      const r = await removeVendor(vendorId);
      if (r.success) {
        // Remove email from To field if present
        const currentTo = to.trim();
        const emailToRemove = vendorEmail.toLowerCase();
        const updatedTo = currentTo
          .split(',')
          .map(e => e.trim().toLowerCase())
          .filter(e => e !== emailToRemove)
          .join(', ');
        setTo(updatedTo);
        if (onVendorAdded) onVendorAdded();
      }
    } catch (e) {
      console.error('Failed to remove vendor:', e);
    }
  };

  const isDict = specs && typeof specs === 'object' && !Array.isArray(specs);

  return (
    <div className="overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()} style={{ maxWidth: 1100 }}>
        <div className="modal-head">
          <h2>✉️ Compose & Send Vendor Email</h2>
          <button className="modal-x" onClick={onClose}>×</button>
        </div>

        <div className="modal-body">
          {/* Banner */}
          <div className="email-banner"><span>📦 Product Category: {category}</span></div>

          {/* Tech Spec PDF attachment badge */}
          {techSpecPdf && techSpecPdf.base64 && (
            <div style={{
              display: 'flex', alignItems: 'center', gap: 10,
              padding: '10px 14px',
              background: 'rgba(52,211,153,0.06)',
              border: '1px solid rgba(52,211,153,0.2)',
              borderRadius: 8, marginBottom: 12,
            }}>
              <span style={{ fontSize: 20 }}>📎</span>
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: 13, fontWeight: 600, color: '#34d399' }}>{techSpecPdf.filename}</div>
                <div style={{ fontSize: 11, color: 'var(--text-secondary, #8888a8)', marginTop: 2 }}>
                  Technical specification PDF — will be attached to this email
                </div>
              </div>
              <span style={{
                fontSize: 10, fontWeight: 700, textTransform: 'uppercase', letterSpacing: 0.5,
                background: 'rgba(52,211,153,0.12)', border: '1px solid rgba(52,211,153,0.25)',
                color: '#34d399', padding: '3px 9px', borderRadius: 20,
              }}>Attached</span>
            </div>
          )}

          {/* Vendor list from database - only show for Approved Makes (when make is provided) */}
          {make && vendors.length > 0 && (
            <div style={{
              marginBottom: 14,
              padding: '12px 16px',
              background: 'rgba(99,102,241,0.04)',
              border: '1px solid rgba(99,102,241,0.15)',
              borderRadius: 10,
            }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: 'var(--text-secondary, #8888a8)', marginBottom: 8, textTransform: 'uppercase', letterSpacing: 0.5 }}>
                👤 Vendors for {make} ({vendors.length})
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {vendors.map((v, i) => (
                  <div key={i} style={{
                    display: 'inline-flex', alignItems: 'center', gap: 6,
                    padding: '5px 10px',
                    background: 'rgba(255,255,255,0.04)',
                    border: '1px solid rgba(255,255,255,0.08)',
                    borderRadius: 6, fontSize: 12,
                  }}>
                    <span style={{ fontWeight: 600, color: 'var(--text-primary, #e0e0ef)' }}>{v.vendorName}</span>
                    <span style={{ color: 'var(--text-secondary, #8888a8)' }}>({v.email})</span>
                    <button
                      onClick={() => handleRemoveVendor(v._id, v.email)}
                      style={{
                        background: 'rgba(248,113,113,0.12)',
                        border: '1px solid rgba(248,113,113,0.3)',
                        color: '#f87171',
                        borderRadius: 4,
                        padding: '2px 6px',
                        fontSize: 10,
                        cursor: 'pointer',
                        marginLeft: 2,
                      }}
                      title="Remove this vendor"
                    >
                      ✕
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Specs accordion */}
          {specs && Object.keys(specs).length > 0 && (
            <div className="accordion">
              <button className="accordion-trigger" onClick={() => setShowPreview(!showPreview)}>
                📄 Product Description & Technical Specifications
                <span className={`arr ${showPreview ? 'open' : ''}`}>▼</span>
              </button>
              {showPreview && (
                <div className="accordion-body">
                  {isDict
                    ? Object.entries(specs).map(([name, text]) => (
                      <div key={name} style={{ marginBottom: 14 }}>
                        <strong>{name}:</strong><br />
                        <Markdown>{text || 'No specifications found'}</Markdown>
                        <hr style={{ border: 'none', borderTop: '1px solid var(--border)', margin: '10px 0' }} />
                      </div>
                    ))
                    : typeof specs === 'string' ? <Markdown>{specs}</Markdown> : null
                  }
                </div>
              )}
            </div>
          )}

          {/* To / CC */}
          <div style={{ display: 'flex', gap: 10 }}>
            <div className="field" style={{ flex: 1 }}>
              <label>📬 To (comma-separated)</label>
              <input className="input" placeholder="vendor1@example.com" value={to} onChange={e => setTo(e.target.value)} />
            </div>
            <div className="field" style={{ flex: 1 }}>
              <label>📋 CC (optional)</label>
              <input className="input" placeholder="manager@company.com" value={cc} onChange={e => setCc(e.target.value)} />
            </div>
          </div>

          {/* Add New Vendor - only show for Approved Makes (when make is provided) */}
          {make && (
            <div style={{
              padding: '12px 14px',
              background: 'rgba(52,211,153,0.03)',
              border: '1px dashed rgba(52,211,153,0.2)',
              borderRadius: 10, marginBottom: 10,
            }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: '#34d399', marginBottom: 8 }}>
                ➕ Add New Vendor for {make}
              </div>
              <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
                <div className="field" style={{ flex: 1, margin: 0, minWidth: 150 }}>
                  <label style={{ fontSize: 11 }}>Vendor Name</label>
                  <input
                    className="input"
                    placeholder="Add Vendor Name"
                    value={newVendorName}
                    onChange={e => setNewVendorName(e.target.value)}
                    style={{ fontSize: 13, padding: '7px 10px' }}
                  />
                </div>
                <div className="field" style={{ flex: 1, margin: 0, minWidth: 150 }}>
                  <label style={{ fontSize: 11 }}>Email</label>
                  <input
                    className="input"
                    placeholder="Add Vendor Email"
                    value={newVendorEmail}
                    onChange={e => setNewVendorEmail(e.target.value)}
                    style={{ fontSize: 13, padding: '7px 10px' }}
                    onKeyDown={e => { if (e.key === 'Enter') handleAddVendor(); }}
                  />
                </div>
                <div className="field" style={{ flex: 1, margin: 0, minWidth: 150 }}>
                  <label style={{ fontSize: 11 }}>Product Types (comma-separated)</label>
                  <input
                    className="input"
                    placeholder="e.g., AHU, Chillers"
                    value={newVendorProductTypes}
                    onChange={e => setNewVendorProductTypes(e.target.value)}
                    style={{ fontSize: 13, padding: '7px 10px' }}
                    onKeyDown={e => { if (e.key === 'Enter') handleAddVendor(); }}
                  />
                </div>
                <button
                  className="btn btn-sm"
                  onClick={handleAddVendor}
                  disabled={addingVendor}
                  style={{
                    background: 'rgba(52,211,153,0.12)',
                    border: '1px solid rgba(52,211,153,0.3)',
                    color: '#34d399',
                    whiteSpace: 'nowrap',
                    padding: '7px 14px',
                    marginBottom: 0,
                  }}
                >
                  {addingVendor ? '…' : '➕ Add'}
                </button>
              </div>
              {addVendorMsg && (
                <div style={{
                  marginTop: 6, fontSize: 12, padding: '4px 8px', borderRadius: 6,
                  color: addVendorMsg.success ? '#34d399' : '#f87171',
                  background: addVendorMsg.success ? 'rgba(52,211,153,0.06)' : 'rgba(248,113,113,0.06)',
                }}>
                  {addVendorMsg.message}
                </div>
              )}
            </div>
          )}

          {/* Subject */}
          <div className="field">
            <label>📝 Subject</label>
            <input className="input" value={subject} onChange={e => setSubject(e.target.value)} />
          </div>

          {/* Email body — wysiwyg editable HTML iframe */}
          <div className="field">
            <label style={{ marginBottom: 6, display: 'block' }}>📧 Email Body</label>
            <iframe
              ref={iframeRef}
              srcDoc={currentBody}
              onLoad={(e) => {
                 try {
                     const doc = e.target.contentWindow.document;
                     doc.designMode = "on";
                     doc.body.style.padding = "20px";
                 } catch (err) {}
              }}
              style={{ width: '100%', minHeight: 400, border: '1px solid var(--border)', borderRadius: 8, background: '#fff' }}
              title="Email Preview"
              sandbox="allow-same-origin allow-scripts"
            />
            {techSpecPdf && techSpecPdf.base64 && (
              <div style={{ fontSize: 12, color: 'var(--text-secondary, #8888a8)', marginTop: 6 }}>
                <em>{techSpecPdf.filename}</em> will be sent as a PDF attachment at the end of this email.
              </div>
            )}
          </div>

          {result && (
            <div className={`alert ${result.success ? 'alert-success' : 'alert-error'}`}>
              {result.success ? '✅' : '❌'} {result.message}
            </div>
          )}
        </div>

        <div className="modal-foot">
          <button className="btn btn-outline" onClick={onClose}>Close</button>
          <button className="btn btn-success" onClick={send} disabled={sending}>
            {sending
              ? <><span className="spin" style={{ width: 13, height: 13, borderWidth: 2 }} /> Sending…</>
              : `🚀 Send Email${techSpecPdf ? ' + PDF' : ''}`
            }
          </button>
        </div>
      </div>
    </div>
  );
}
