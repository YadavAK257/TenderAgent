import { useState, useEffect } from 'react';
import { extractTender, extractBoq, generateEmail, extractTechSpec, refineTechSpec, fetchVendorsByMake } from '../api';
import Markdown from '../components/Markdown.jsx';
import EmailDialog from '../components/EmailDialog.jsx';

/* ── Regex for BOQ summary display ── */
const R_BOQ_TITLE = /(?:^##\s*\*{0,2}\s*(?:8\.\s*)?(?:BILL\s+OF\s+QUANTITIES\s*(?:\(BOQ\))?|BOQ\s+SUMMARY)\s*\*{0,2}\n*)/mi;

/* ── Regex to locate Section 7: APPROVED MAKES in the full tender output ── */
const R_APPROVED_HEADING = /^(?:---\s*\n)?##\s*\*{0,2}\s*(?:7\.?\s*)?APPROVED\s+MAKES\s*\*{0,2}/im;

/* ── Regex to find the next major section heading (## with a number) after Approved Makes ── */
const R_NEXT_SECTION = /(?:\n---\s*\n)?^##\s*\*{0,2}\s*\d+/m;

/**
 * Extract the raw Approved Makes markdown section from the full tender result.
 * Returns the raw text of the section, or null if not found.
 */
function extractApprovedMakesSection(fullText) {
  if (!fullText) return null;

  const match = fullText.match(R_APPROVED_HEADING);
  if (!match) return null;

  const startIdx = match.index;
  // Find where the next section starts (or end of doc)
  const rest = fullText.slice(startIdx + match[0].length);
  const nextMatch = rest.match(R_NEXT_SECTION);
  const endIdx = nextMatch
    ? startIdx + match[0].length + nextMatch.index
    : fullText.length;

  return fullText.slice(startIdx, endIdx).trim();
}

/**
 * Remove the Approved Makes section (and preceding ---) from the full tender text
 * so it doesn't display on the "Full Tender Summary" tab.
 */
function stripApprovedMakesFromFull(fullText) {
  if (!fullText) return '';
  const match = fullText.match(R_APPROVED_HEADING);
  if (!match) return fullText;

  const startIdx = match.index;
  const rest = fullText.slice(startIdx + match[0].length);
  const nextMatch = rest.match(R_NEXT_SECTION);

  if (nextMatch) {
    // There's a section after — stitch before + after
    return (fullText.slice(0, startIdx) + rest.slice(nextMatch.index)).trim();
  }
  // Approved Makes is the last section — just trim it off
  return fullText.slice(0, startIdx).trim();
}

/* ── Known product types for matching ── */
const KNOWN_PRODUCT_TYPES = [
  'AHU', 'Insulation', 'Cables', 'ADPs', 'Fans', 'Cable Tray',
  'Electrical Panel', 'GI Duct', 'PI Duct', 'Valves', 'Pumps',
  'FCU', 'Chilled Water cassette', 'VRV', 'Non VRV', 'Chillers',
  'AC', 'Air Conditioner', 'Chiller', 'Fan', 'Pump', 'Motor',
  'Duct', 'Panel', 'Switchgear', 'Transformer'
];

/**
 * Extract product types from products text by matching known types
 * Uses word boundary matching to avoid partial matches (e.g., VRV matching Non VRV)
 */
function extractProductTypes(productsText) {
  if (!productsText) return [];
  const found = [];
  const upperText = productsText.toUpperCase();
  for (const type of KNOWN_PRODUCT_TYPES) {
    // Use word boundary regex to match whole words only
    const regex = new RegExp(`\\b${type.toUpperCase()}\\b`);
    if (regex.test(upperText)) {
      found.push(type);
    }
  }
  return found.length > 0 ? found : ['General'];
}
const R_CLASS_HEADING = /^(?:[#]{1,6}\s*)?\*{0,2}\s*(?:\d+[.)]\s*)?([ABC])\s*Class\b.*$/im;

/**
 * Parse approved makes markdown into structured data.
 * Returns: [{ classLabel: string, brands: [{ sno, products, brand, productTypes }] }]
 *
 * Strategy:
 *  1. Split by class headings (A Class, B Class, C Class)
 *  2. Within each class block, parse markdown table rows
 *  3. Each data row → { sno, products, brand, productTypes }
 */
function parseApprovedMakes(sectionText) {
  if (!sectionText) return [];

  const lines = sectionText.split('\n');
  const classes = [];
  let current = null;

  for (const line of lines) {
    const stripped = line.trim();
    if (!stripped) continue;

    // ── Detect class heading ──
    const classMatch = stripped.match(R_CLASS_HEADING);
    if (classMatch) {
      const letter = classMatch[1].toUpperCase();
      current = { classLabel: `${letter} Class`, brands: [] };
      classes.push(current);
      continue;
    }

    // ── Skip non-table lines ──
    if (!stripped.startsWith('|') || !stripped.endsWith('|')) continue;

    // ── Skip separator rows  (|---|---|---| or |:---:|:---:|) ──
    if (/^\|[\s\-:|]+\|$/.test(stripped)) continue;

    // ── Skip header rows ──
    if (/S\.?\s*No|Serial|Sl\.?|Sr\.?/i.test(stripped) &&
        /Material|Equipment|Product|Brand|Make/i.test(stripped)) continue;

    // ── Parse data row ──
    const cells = stripped
      .split('|')
      .slice(1, -1)                       // drop leading/trailing empty splits
      .map(c => c.trim().replace(/\*\*/g, ''));

    const valid = cells.filter(c => c && !/^[-:]+$/.test(c));
    if (valid.length < 2) continue;

    // If no class heading appeared yet, create a default bucket
    if (!current) {
      current = { classLabel: 'Approved Makes', brands: [] };
      classes.push(current);
    }

    let sno, products, brand;
    const isSerial = /^\d+[.)]?\s*$/.test(valid[0]);

    if (valid.length >= 3 && isSerial) {
      sno = valid[0];
      products = valid[1];
      brand = valid.slice(2).join(', ');
    } else if (valid.length >= 3) {
      sno = '-';
      products = valid[0];
      brand = valid.slice(1).join(', ');
    } else {
      // 2 columns
      sno = '-';
      products = valid[0];
      brand = valid[1];
    }

    // Final guard: skip rows that are just repeated headers
    if (/^(?:s\.?no|serial|number)$/i.test(products)) continue;
    if (/^(?:approved|makes?|brands?|vendors?)$/i.test(brand)) continue;

    // Extract product types from products text
    const productTypes = extractProductTypes(products);

    current.brands.push({ sno, products, brand, productTypes });
  }

  return classes.filter(c => c.brands.length > 0);
}


/** Sanitize text for jsPDF — replace Unicode chars unsupported by built-in Helvetica */
function sanitizeForPdf(text) {
  if (!text) return '';
  return String(text)
    .replace(/\u2264/g, '<=')       // ≤
    .replace(/\u2265/g, '>=')       // ≥
    .replace(/\u00b0/g, ' deg')     // °
    .replace(/\u00b3/g, '^3')       // ³  (e.g. m³ → m^3)
    .replace(/\u00b2/g, '^2')       // ²  (e.g. m² → m^2)
    .replace(/\u00b1/g, '+/-')      // ±
    .replace(/\u2013/g, '-')        // – (en dash)
    .replace(/\u2014/g, '--')       // — (em dash)
    .replace(/\u00d7/g, 'x')        // ×
    .replace(/\u00b5/g, 'u')        // µ (micro)
    .replace(/\u03bc/g, 'u')        // μ (mu)
    .replace(/\u0394/g, 'Delta')    // Δ
    .replace(/\u03c6/g, 'phi')      // φ
    .replace(/\u2019/g, "'")        // ' (right single quote)
    .replace(/\u2018/g, "'")        // ' (left single quote)
    .replace(/\u201c/g, '"')        // " (left double quote)
    .replace(/\u201d/g, '"')        // " (right double quote)
    .replace(/\u2026/g, '...')      // … (ellipsis)
    .replace(/\u2022/g, '-')        // • (bullet)
    .replace(/\u00ae/g, '(R)')      // ®
    .replace(/\u2122/g, '(TM)')     // ™
    // Catch-all: replace remaining non-ASCII with '?'
    .replace(/[^\x00-\x7F]/g, (ch) => {
      // Try common superscripts/subscripts
      const sup = { '\u2070':'0','\u00b9':'1','\u2074':'4','\u2075':'5','\u2076':'6','\u2077':'7','\u2078':'8','\u2079':'9' };
      return sup[ch] || '?';
    });
}

/** Convert spec markdown → PDF base64 using jsPDF loaded from CDN */
async function generateSpecPdf(category, specMarkdown) {
  if (!window.jspdf) {
    await new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = 'https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js';
      script.onload = resolve;
      script.onerror = reject;
      document.head.appendChild(script);
    });
  }

  const { jsPDF } = window.jspdf;
  const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' });

  const pageW = doc.internal.pageSize.getWidth();
  const margin = 14;
  const contentW = pageW - margin * 2;
  let y = 20;

  // Title
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(14);
  doc.setTextColor(60, 60, 60);
  doc.text(sanitizeForPdf(`Technical Specification - ${category}`), margin, y);
  y += 8;

  // Divider
  doc.setDrawColor(180, 180, 180);
  doc.line(margin, y, pageW - margin, y);
  y += 6;

  // Parse markdown table rows
  const lines = specMarkdown.split('\n');
  const rows = [];
  for (const line of lines) {
    const t = line.trim();
    if (!t.startsWith('|') || !t.endsWith('|')) continue;
    if (/^\|[\s\-:|]+\|$/.test(t)) continue;
    const cells = t.split('|')
      .filter((_, i, a) => i > 0 && i < a.length - 1)
      .map(c => sanitizeForPdf(c.trim().replace(/\*\*/g, '')));
    if (cells.length >= 3 && cells[0] && cells[1]) rows.push(cells);
  }

  if (rows.length === 0) {
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(10);
    doc.text(sanitizeForPdf(specMarkdown.replace(/[#*|]/g, '').trim()), margin, y, { maxWidth: contentW });
    return doc.output('datauristring').split(',')[1];
  }

  // Column widths: No | Parameter | Specification
  const colW = [12, 68, contentW - 80];

  // Header row
  doc.setFillColor(99, 102, 241);
  doc.rect(margin, y, contentW, 8, 'F');
  doc.setTextColor(255, 255, 255);
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(9);
  let x = margin + 2;
  ['No', 'Parameter', 'Specification'].forEach((h, i) => { doc.text(h, x, y + 5.5); x += colW[i]; });
  y += 8;

  // Data rows (skip header row from markdown)
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(8.5);

  rows.slice(1).forEach((row, idx) => {
    const paramLines = doc.splitTextToSize(row[1] || '', colW[1] - 4);
    const specLines = doc.splitTextToSize(row[2] || '', colW[2] - 4);
    const rowH = Math.max(paramLines.length, specLines.length) * 4.5 + 4;

    if (y + rowH > doc.internal.pageSize.getHeight() - 14) {
      doc.addPage(); y = 16;
    }

    if (idx % 2 === 0) {
      doc.setFillColor(245, 245, 250);
      doc.rect(margin, y, contentW, rowH, 'F');
    }

    doc.setDrawColor(220, 220, 230);
    doc.rect(margin, y, contentW, rowH, 'S');

    x = margin + 2;
    doc.setTextColor(80, 80, 100);
    doc.text(row[0] || String(idx + 1), x, y + 5.5);
    x += colW[0];

    doc.setFont('helvetica', 'bold');
    doc.setTextColor(40, 40, 60);
    doc.text(paramLines, x, y + 5.5);
    x += colW[1];

    doc.setFont('helvetica', 'normal');
    doc.setTextColor(80, 80, 100);
    doc.text(specLines, x, y + 5.5);

    y += rowH;
  });

  // Footer
  doc.setFontSize(7.5);
  doc.setTextColor(160, 160, 160);
  doc.text(
    `Generated by TenderAI  -  ${new Date().toLocaleDateString()}`,
    margin,
    doc.internal.pageSize.getHeight() - 8
  );

  return doc.output('datauristring').split(',')[1];
}


export default function TenderExtraction({ processed, smtpConfig, activeSessionResult, liveExtractionResult, setLiveExtractionResult, onClearSession }) {
  const [tab, setTab] = useState('full');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const [viewTab, setViewTab] = useState('summary');
  const [catFilter, setCatFilter] = useState('All Categories');
  const [makesFilter, setMakesFilter] = useState('All Classes');

  const [dialog, setDialog] = useState(null);
  const [specModal, setSpecModal] = useState(null);

  // Vendor state for Approved Makes → Email flow
  const [dialogVendors, setDialogVendors] = useState([]);
  const [dialogMake, setDialogMake] = useState('');
  const [dialogProductType, setDialogProductType] = useState('');
  const [vendorCounts, setVendorCounts] = useState({});  // { brand: count }

  const fullResult = activeSessionResult?.results?.full_tender?.result 
                  || liveExtractionResult?.full_tender 
                  || '';

  const boqResult = activeSessionResult?.results?.email_parsing 
                 || liveExtractionResult?.email_parsing 
                 || null;

  // Parse approved makes from full tender result
  const approvedMakesSection = extractApprovedMakesSection(fullResult);
  const parsedMakes = parseApprovedMakes(approvedMakesSection);

  // Fetch vendor counts when Approved Makes tab is active
  useEffect(() => {
    if (tab !== 'makes' || parsedMakes.length === 0) return;
    // Get unique brands with their product types
    const brandProductTypes = {};
    parsedMakes.forEach(c => {
      c.brands.forEach(b => {
        if (!brandProductTypes[b.brand]) {
          brandProductTypes[b.brand] = new Set();
        }
        if (b.productTypes && b.productTypes.length > 0) {
          b.productTypes.forEach(pt => brandProductTypes[b.brand].add(pt));
        }
      });
    });
    
    let cancelled = false;
    (async () => {
      const counts = {};
      for (const [brand, productTypes] of Object.entries(brandProductTypes)) {
        try {
          // Use the first product type for counting
          const firstProductType = Array.from(productTypes)[0];
          const vendors = await fetchVendorsByMake(brand, firstProductType);
          if (Array.isArray(vendors)) counts[brand] = vendors.length;
        } catch (e) { /* ignore */ }
      }
      if (!cancelled) setVendorCounts(prev => ({ ...prev, ...counts }));
    })();
    return () => { cancelled = true; };
  }, [tab, approvedMakesSection]);

  const run = async () => {
    if (onClearSession) onClearSession();
    setLoading(true); setError('');
    try {
      if (tab === 'full' || tab === 'makes') {
        const r = await extractTender();
        if (r.success) {
          setLiveExtractionResult(prev => ({ ...prev, full_tender: r.result || '' }));
          setViewTab('summary');
        } else setError(r.message || 'Extraction failed.');
      } else {
        const r = await extractBoq();
        if (r.success !== false && !r.error) {
          setLiveExtractionResult(prev => ({ ...prev, email_parsing: r }));
        } else setError(r.message || 'BOQ extraction failed.');
      }
      // Reload session list after extraction
      if (window.__reloadSessions) window.__reloadSessions();
    } catch (e) { setError(e.message); }
    finally { setLoading(false); }
  };


  const openEmail = async (cat, variants, catSpecs, techSpecPdf = null) => {
    try {
      const sm = catSpecs && typeof catSpecs === 'object' ? catSpecs : {};
      const r = await generateEmail(cat, variants, sm);
      const pdf = (r.techSpecPdf && r.techSpecPdf.base64) ? r.techSpecPdf : techSpecPdf;
      setDialog({ category: cat, emailData: r, specs: sm, techSpecPdf: pdf });
    } catch (e) { setError(`Email generation failed: ${e.message}`); }
  };

  const openMakeEmail = async (brand, products, classLabel, productType = null) => {
    console.log(`[TenderExtraction] openMakeEmail: brand=${brand}, products=${products}, productType=${productType}`);

    // Fetch vendors from database by product type (primary) or make (fallback)
    let vendors = [];
    try {
      const fetched = await fetchVendorsByMake(brand, productType);
      if (Array.isArray(fetched)) vendors = fetched;
    } catch (e) {
      console.warn('Could not fetch vendors for', brand, e);
    }

    setDialogVendors(vendors);
    setDialogMake(brand);
    setDialogProductType(productType);

    const subject = `Enquiry for Approved Make ${brand}`;
    const body = `<html><body style="font-family:Arial,sans-serif;color:#222">`
      + `<p>Dear ${brand} Team,</p>`
      + `<p>We are currently working on an HVAC tender project and your brand has been listed as an approved make for the following items:</p>`
      + `<table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse;margin:12px 0;min-width:400px">`
      + `<tr style="background:#f4f4f4"><th style="text-align:left;padding:8px">Class</th><th style="text-align:left;padding:8px">Materials / Products</th></tr>`
      + `<tr><td style="padding:8px">${classLabel}</td><td style="padding:8px">${products}</td></tr>`
      + `</table>`
      + `<p>We would appreciate it if you could share the following:</p>`
      + `<ul><li>Latest product catalogue / datasheet</li><li>Budgetary pricing for the listed items</li><li>Lead time and availability</li><li>Authorized dealer / channel partner contacts (if applicable)</li></ul>`
      + `<p>Please feel free to reach out for any clarifications regarding the project scope.</p>`
      + `<p>Best regards</p>`
      + `</body></html>`;
    setDialog({
      category: brand,
      emailData: { subject, body, body_without_specs: body },
      specs: {},
      techSpecPdf: null,
    });
  };

  const openTechSpec = async (category) => {
    setSpecModal({ category, status: 'loading', result: '', error: '' });
    try {
      const r = await extractTechSpec(category);
      if (r.success) setSpecModal({ category, status: 'done', result: r.result || '', error: '' });
      else setSpecModal({ category, status: 'error', result: '', error: r.message || 'Extraction failed.' });
    } catch (e) {
      setSpecModal({ category, status: 'error', result: '', error: e.message });
    }
  };

  const addSpecToMail = async (category) => {
    setSpecModal(m => ({ ...m, status: 'generating-pdf' }));
    try {
      const pdfBase64 = await generateSpecPdf(category, specModal.result);
      setSpecModal(m => ({ ...m, status: 'done' }));

      const grp = boqResult?.grouped || {};
      const spc = boqResult?.specs || {};
      await openEmail(category, grp[category] || [], spc[category], {
        base64: pdfBase64,
        filename: `TechSpec_${category.replace(/[^a-zA-Z0-9]/g, '_')}.pdf`,
        mimetype: 'application/pdf',
      });
    } catch (e) {
      setSpecModal(m => ({ ...m, status: 'done', error: `PDF generation failed: ${e.message}` }));
    }
  };

  if (!processed) {
    return (
      <div>
        <div className="page-head"><h2>📄 Tender Extraction</h2><p>Extract structured information from tender documents</p></div>
        <div className="alert alert-warning">⚠️ Please upload and process documents first from the sidebar.</div>
      </div>
    );
  }

  const grouped = boqResult?.grouped || {};
  const specs = boqResult?.specs || {};
  const allCats = Object.keys(grouped);
  const totalItems = Object.values(grouped).reduce((s, v) => s + v.length, 0);
  const shown = catFilter === 'All Categories' ? Object.entries(grouped) : [[catFilter, grouped[catFilter] || []]];

  return (
    <div>
      <div className="page-head">
        <h2>📄 Tender Extraction</h2>
        <p>Extract and parse tender documents for BOQ, specifications, and vendor emails</p>
      </div>

      <div className="tabs">
        <button className={`tab-btn ${tab === 'full' ? 'active' : ''}`} onClick={() => setTab('full')}>📋 Full Tender Summary</button>
        <button className={`tab-btn ${tab === 'makes' ? 'active' : ''}`} onClick={() => setTab('makes')}>🏭 Approved Makes</button>
        <button className={`tab-btn ${tab === 'email' ? 'active' : ''}`} onClick={() => setTab('email')}>📧 BOQ</button>
      </div>

      <button className="btn btn-primary btn-lg" onClick={run} disabled={loading} style={{ marginBottom: 20 }}>
        {loading ? <><span className="spin" style={{ width: 14, height: 14, borderWidth: 2 }} /> Extracting…</> : '🚀 Run Extraction'}
      </button>

      {error && <div className="alert alert-error" style={{ marginBottom: 14 }}>❌ {error}</div>}

      {/* FULL EXTRACTION */}
      {tab === 'full' && (() => {
        // Strip Approved Makes and BOQ SUMMARY — they have their own tabs
        let cleanedResult = fullResult || '';
        // Remove Approved Makes (may be last section, so allow match to end of string)
        cleanedResult = cleanedResult.replace(/\n*---\s*\n*##\s*\*{0,2}\s*(?:\d+\.\s*)?APPROVED\s+MAKES[\s\S]*?(?=\n*---\s*\n*##\s*\*{0,2}\s*\d+\.|$)/i, '').trim();
        // Remove BOQ SUMMARY (any number)
        cleanedResult = cleanedResult.replace(/\n*---\s*\n*##\s*\*{0,2}\s*(?:\d+\.\s*)?BOQ\s+SUMMARY[\s\S]*/i, '').trim();
        return cleanedResult ? (
          <div>
            <div className="card" style={{ marginTop: 0 }}>
              <Markdown>{cleanedResult}</Markdown>
            </div>
          </div>
        ) : (
          <div className="card" style={{ padding: '40px 20px', textAlign: 'center', color: 'var(--text-muted)' }}>
            Run extraction to see results here
          </div>
        );
      })()}

      {/* APPROVED MAKES */}
      {tab === 'makes' && (
        parsedMakes.length > 0 ? (
          <div>
            <div className="page-head" style={{ marginBottom: 4 }}>
              <h2 style={{ fontSize: '1.25rem' }}>Approved Makes</h2>
              <span style={{ color: 'var(--text-secondary)', fontSize: '0.82rem' }}>
                <b>{parsedMakes.reduce((s, c) => s + c.brands.length, 0)}</b> brands across <b>{parsedMakes.length}</b> classes
              </span>
            </div>

            <div className="filter-bar" style={{ marginBottom: 14 }}>
              <div className="field">
                <label>Filter by Class</label>
                <select className="select" value={makesFilter} onChange={e => setMakesFilter(e.target.value)}>
                  <option>All Classes</option>
                  {parsedMakes.map(c => <option key={c.classLabel}>{c.classLabel}</option>)}
                </select>
              </div>
              <div className="stats">
                <div className="stat">🏭 Brands: <b>{parsedMakes.reduce((s, c) => s + c.brands.length, 0)}</b></div>
              </div>
            </div>

            {parsedMakes
              .filter(c => makesFilter === 'All Classes' || c.classLabel === makesFilter)
              .map(cls => (
              <div key={cls.classLabel} style={{ marginBottom: 20 }}>
                <h3 style={{ fontSize: '1rem', marginBottom: 8, color: 'var(--text-primary)' }}>
                  {cls.classLabel === 'A Class' ? '1.' : cls.classLabel === 'B Class' ? '2.' : '3.'} {cls.classLabel} Approved Makes
                </h3>
                {cls.brands.map((b, i) => (
                  <div key={i} className="cat-panel">
                    <div className="cat-head">
                      <h3>
                        <span>📦</span> {b.products}
                        <span className="badge badge-accent" style={{ marginLeft: 6 }}>{b.brand}</span>
                      </h3>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        {vendorCounts[b.brand] !== undefined && (
                          <span style={{
                            fontSize: 11, fontWeight: 600, padding: '2px 8px', borderRadius: 12,
                            background: 'rgba(99,102,241,0.1)', color: '#818cf8',
                            border: '1px solid rgba(99,102,241,0.2)',
                          }}>👤 {vendorCounts[b.brand]}</span>
                        )}
                        <button className="btn btn-primary btn-sm" onClick={() => openMakeEmail(b.brand, b.products, cls.classLabel, b.productTypes?.[0])}>📧 Email Vendor</button>
                      </div>
                    </div>
                    <div className="cat-body" style={{ padding: '10px 16px', fontSize: '0.88rem', color: 'var(--text-secondary)' }}>
                      <strong>Make:</strong> {b.brand}
                    </div>
                  </div>
                ))}
              </div>
            ))}
          </div>
        ) : (
          <div className="card" style={{ padding: '40px 20px', textAlign: 'center', color: 'var(--text-muted)' }}>
            {fullResult ? 'No approved makes found in the extraction result.' : 'Run Full Tender Summary first to see approved makes here.'}
          </div>
        )
      )}

      {/* BOQ */}
      {tab === 'email' && (
        boqResult ? (
          <div>
            


            <div className="page-head" style={{ marginBottom: 4 }}>
              <h2 style={{ fontSize: '1.15rem' }}>📧 BOQ</h2>
            </div>

            <div className="filter-bar">
              <div className="field">
                <label>Filter by Product Category</label>
                <select className="select" value={catFilter} onChange={(e) => setCatFilter(e.target.value)}>
                  <option>All Categories</option>
                  {allCats.map((c) => <option key={c}>{c}</option>)}
                </select>
              </div>
              <div className="stats">
                <div className="stat">📦 Categories: <b>{allCats.length}</b></div>
                <div className="stat">📋 Items: <b>{totalItems}</b></div>
              </div>
            </div>

            {shown.map(([cat, variants]) => (
              <CategoryPanel
                key={cat}
                category={cat}
                variants={variants}
                catSpec={specs[cat]}
                onEmail={() => openEmail(cat, variants, specs[cat])}
                onTechSpec={() => openTechSpec(cat)}
              />
            ))}
          </div>
        ) : (
          <div className="card" style={{ padding: '40px 20px', textAlign: 'center', color: 'var(--text-muted)' }}>
            Run extraction to see results here
          </div>
        )
      )}

      {/* Email dialog */}
      {dialog && (
        <EmailDialog
          category={dialog.category}
          emailData={dialog.emailData}
          specs={dialog.specs}
          smtpConfig={smtpConfig}
          techSpecPdf={dialog.techSpecPdf}
          vendors={dialogVendors}
          make={dialogMake}
          productType={dialogProductType}
          onVendorAdded={async () => {
            // Refresh vendor count for this make
            try {
              const v = await fetchVendorsByMake(dialogMake, dialogProductType);
              if (Array.isArray(v)) {
                setDialogVendors(v);
                setVendorCounts(prev => ({ ...prev, [dialogMake]: v.length }));
              }
            } catch (e) {}
          }}
          onClose={() => { setDialog(null); setDialogVendors([]); setDialogMake(''); setDialogProductType(''); }}
        />
      )}

      {/* Tech Spec Modal */}
      {specModal && (
        <TechSpecModal
          modal={specModal}
          onRefine={async () => {
            setSpecModal(m => ({ ...m, status: 'refining' }));
            try {
              const r = await refineTechSpec(specModal.result);
              if (r.success) setSpecModal(m => ({ ...m, status: 'done', result: r.result }));
              else setSpecModal(m => ({ ...m, status: 'error', error: r.message }));
            } catch (e) { setSpecModal(m => ({ ...m, status: 'error', error: e.message })); }
          }}
          onAddToMail={() => addSpecToMail(specModal.category)}
          onClose={() => setSpecModal(null)}
        />
      )}
    </div>
  );
}


/* ── CategoryPanel ── */
function CategoryPanel({ category, variants, catSpec, onEmail, onTechSpec }) {
  const [showSpec, setShowSpec] = useState(false);
  const tableLines = [
    '| Variant | Description | Unit | Qty | Class |',
    '|---------|-------------|------|-----|-------|',
    ...variants.map(v => `| ${v.variant || ''} | ${v.description || ''} | ${v.unit || ''} | ${v.qty || ''} | ${v.boq_class || ''} |`),
  ];
  const hasSpec = catSpec && (typeof catSpec === 'string' ? catSpec.trim() : Object.keys(catSpec).length > 0);

  return (
    <div className="cat-panel">
      <div className="cat-head">
        <h3>
          <span>📦</span> {category}
          <span className="badge badge-accent" style={{ marginLeft: 6 }}>{variants.length} item{variants.length !== 1 ? 's' : ''}</span>
        </h3>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <button className="btn btn-sm" style={{ background: 'transparent', border: '1px solid rgba(167,139,250,0.4)', color: '#a78bfa', cursor: 'pointer' }} onClick={onTechSpec}>
            📋 Tech Spec
          </button>
          <button className="btn btn-primary btn-sm" onClick={onEmail}>📧 Email Vendor</button>
        </div>
      </div>
      <div className="cat-body">
        {hasSpec && (
          <div className="accordion" style={{ marginBottom: 10 }}>
            <button className="accordion-trigger" onClick={() => setShowSpec(!showSpec)}>
              📄 View Description & Specs for {category}
              <span className={`arr ${showSpec ? 'open' : ''}`}>▼</span>
            </button>
            {showSpec && (
              <div className="accordion-body">
                {typeof catSpec === 'string' ? <Markdown>{catSpec}</Markdown>
                  : Object.entries(catSpec).map(([name, text]) => (
                    <div key={name} style={{ marginBottom: 12 }}><strong>{name}:</strong><br /><Markdown>{text || 'No specifications found'}</Markdown></div>
                  ))}
              </div>
            )}
          </div>
        )}
        <Markdown>{tableLines.join('\n')}</Markdown>
      </div>
    </div>
  );
}


/* ── TechSpecModal ── */
function TechSpecModal({ modal, onRefine, onAddToMail, onClose }) {
  const { category, status, result, error } = modal;
  const [copied, setCopied] = useState(false);

  const isLoading = ['loading', 'refining', 'generating-pdf'].includes(status);
  const loadingText = {
    loading: 'Extracting specification from documents…',
    refining: 'Polishing for tender submission…',
    'generating-pdf': 'Generating PDF & opening email composer…',
  }[status] || '';

  return (
    <div
      style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.65)', backdropFilter: 'blur(6px)', zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 20 }}
      onClick={e => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div style={{ background: 'var(--surface, #13131c)', border: '1px solid var(--border, rgba(255,255,255,0.1))', borderRadius: 14, width: '100%', maxWidth: 860, maxHeight: '90vh', display: 'flex', flexDirection: 'column', overflow: 'hidden', boxShadow: '0 24px 80px rgba(0,0,0,0.6)' }}>

        {/* Header */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '16px 22px', borderBottom: '1px solid var(--border, rgba(255,255,255,0.08))' }}>
          <div>
            <div style={{ fontWeight: 700, fontSize: 15 }}>📋 Technical Specification</div>
            <div style={{ fontSize: 12, color: 'var(--text-secondary, #8888a8)', marginTop: 2 }}>
              {category}
              {status === 'done' && <span style={{ marginLeft: 8, fontSize: 10, fontWeight: 700, background: 'rgba(52,211,153,0.1)', border: '1px solid rgba(52,211,153,0.2)', color: '#34d399', padding: '2px 8px', borderRadius: 20, textTransform: 'uppercase' }}>Extracted</span>}
            </div>
          </div>
          <button onClick={onClose} style={{ width: 30, height: 30, borderRadius: 8, background: 'var(--surface-2,#1a1a26)', border: '1px solid var(--border,rgba(255,255,255,0.08))', color: 'var(--text-secondary,#8888a8)', cursor: 'pointer', fontSize: 16, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>✕</button>
        </div>

        {/* Body */}
        <div style={{ flex: 1, overflowY: 'auto', padding: 22 }}>
          {isLoading && (
            <div style={{ textAlign: 'center', padding: '48px 0', color: 'var(--text-secondary,#8888a8)' }}>
              <div className="spin" style={{ width: 28, height: 28, margin: '0 auto 16px', border: '3px solid rgba(167,139,250,0.3)', borderTopColor: '#a78bfa' }} />
              <div style={{ fontSize: 14 }}>{loadingText}</div>
            </div>
          )}
          {status === 'error' && <div className="alert alert-error">❌ {error}</div>}
          {status === 'done' && result && (
            result.includes('Specification not found')
              ? <div style={{ textAlign: 'center', padding: '32px 0', color: 'var(--text-secondary,#8888a8)' }}><div style={{ fontSize: 40, marginBottom: 12 }}>🔍</div><div>Specification not found in the uploaded documents.</div></div>
              : <Markdown>{result}</Markdown>
          )}
        </div>

        {/* Footer */}
        <div style={{ padding: '12px 22px', borderTop: '1px solid var(--border,rgba(255,255,255,0.08))', display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
          {status === 'done' && result && !result.includes('Specification not found') && (
            <>
              <button className="btn btn-sm" style={{ background: 'var(--surface-2,#1a1a26)', border: '1px solid var(--border)', color: 'var(--text-secondary)' }} onClick={() => { navigator.clipboard.writeText(result).then(() => { setCopied(true); setTimeout(() => setCopied(false), 2000); }); }}>
                {copied ? '✓ Copied' : '📋 Copy'}
              </button>
              <button className="btn btn-sm" style={{ background: 'transparent', border: '1px solid rgba(167,139,250,0.4)', color: '#a78bfa' }} onClick={onRefine}>
                ✦ Refine &amp; Polish
              </button>
              <button className="btn btn-sm" style={{ background: 'rgba(52,211,153,0.1)', border: '1px solid rgba(52,211,153,0.3)', color: '#34d399' }} onClick={onAddToMail}>
                📎 Add to Mail
              </button>
            </>
          )}
          <button className="btn btn-sm" style={{ background: 'var(--surface-2,#1a1a26)', border: '1px solid var(--border)', color: 'var(--text-secondary)' }} onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  );
}
