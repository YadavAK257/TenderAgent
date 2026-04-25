/**
 * api.js — Centralised API calls to the Node.js backend
 */

const BASE = '/api';

async function request(endpoint, options = {}) {
  const url = `${BASE}${endpoint}`;
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...options.headers },
    ...options,
  });
  const data = await res.json();
  if (!res.ok && !data.message) {
    throw new Error(`Request failed: ${res.statusText}`);
  }
  return data;
}

export async function healthCheck() {
  return request('/health');
}

export async function uploadFiles(files) {
  const formData = new FormData();
  files.forEach((file) => formData.append('files', file));
  const res = await fetch(`${BASE}/upload`, {
    method: 'POST',
    body: formData,
  });
  return res.json();
}

export async function processDocuments() {
  return request('/process', { method: 'POST' });
}

export async function askQuestion(question, force = false) {
  const qs = force ? '?force=true' : '';
  return request(`/qa${qs}`, {
    method: 'POST',
    body: JSON.stringify({ question, function: "Document Q&A" }),
  });
}

export async function extractTender(force = false) {
  const qs = force ? '?force=true' : '';
  return request(`/extract${qs}`, { 
    method: 'POST',
    body: JSON.stringify({ function: "Full Tender Summary" }),
  });
}

export async function extractBoq(force = false) {
  const qs = force ? '?force=true' : '';
  return request(`/extract-boq${qs}`, { 
    method: 'POST',
    body: JSON.stringify({ function: "Email Parsing" }),
  });
}

export async function generateEmail(category, variants, specsMap) {
  return request('/generate-email', {
    method: 'POST',
    body: JSON.stringify({ category, variants, specs_map: specsMap || {} }),
  });
}

export async function sendEmail(payload) {
  return request('/send-email', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function updateSmtpConfig(config) {
  return request('/smtp-config', {
    method: 'POST',
    body: JSON.stringify(config),
  });
}

// ── NEW: TenderSpecAI ──────────────────────────────────────────

/** Detect all equipment types present in the uploaded PDFs */
export async function detectEquipment() {
  return request('/tech-spec/detect', { method: 'POST' });
}

/** Extract tech spec for one equipment name */
export async function extractTechSpec(equipment) {
  return request('/tech-spec/extract', {
    method: 'POST',
    body: JSON.stringify({ equipment }),
  });
}

/** Refine an already-extracted tech spec */
export async function refineTechSpec(spec) {
  return request('/tech-spec/refine', {
    method: 'POST',
    body: JSON.stringify({ spec }),
  });
}

// ── NEW: Session / Cache API ──────────────────────────────────────

/** List all sessions (newest first) */
export async function fetchSessions() {
  return request('/sessions');
}

/** Get full session by ID */
export async function fetchSession(id) {
  return request(`/sessions/${id}`);
}

/** Touch session to update last_used_at */
export async function touchSession(id) {
  return request(`/sessions/${id}/touch`, { method: 'PATCH' });
}

/** Check if current backend files match the session files */
export async function checkSessionFiles(id) {
  return request(`/sessions/${id}/check`);
}

/** Delete session by ID */
export async function deleteSession(id) {
  return request(`/sessions/${id}`, { method: 'DELETE' });
}

/** Update session (label, project_id) */
export async function updateSession(id, data) {
  return request(`/sessions/${id}`, { method: 'PUT', body: JSON.stringify(data) });
}

/** List all projects */
export async function fetchProjects() {
  return request('/projects');
}

/** Create project */
export async function createProject(name) {
  return request('/projects', { method: 'POST', body: JSON.stringify({ name }) });
}

/** Update project name */
export async function renameProject(id, name) {
  return request(`/projects/${id}`, { method: 'PUT', body: JSON.stringify({ name }) });
}

/** Delete project */
export async function deleteProject(id) {
  return request(`/projects/${id}`, { method: 'DELETE' });
}

/** Upload files with optional force flag */
export async function uploadFilesWithForce(files, force = false) {
  const formData = new FormData();
  files.forEach((file) => formData.append('files', file));
  const qs = force ? '?force=true' : '';
  const res = await fetch(`${BASE}/upload${qs}`, {
    method: 'POST',
    body: formData,
  });
  return res.json();
}

// ── Vendor Management ──────────────────────────────────────────

/** Fetch vendors by product type (primary) or make (fallback) */
export async function fetchVendorsByMake(make, productType = null) {
  console.log(`[API] fetchVendorsByMake called with make: ${make}, productType: ${productType}`);
  const params = new URLSearchParams();
  if (make) params.append('make', make);
  if (productType) params.append('productType', productType);
  return request(`/vendors/by-make?${params.toString()}`);
}

/** Add a new vendor (employee-added) */
export async function addVendor(make, productTypes, email, vendorName) {
  return request('/vendors/add', {
    method: 'POST',
    body: JSON.stringify({ make, productTypes, email, vendorName }),
  });
}

/** Remove a vendor by ID */
export async function removeVendor(vendorId) {
  return request(`/vendors/${vendorId}`, { method: 'DELETE' });
}