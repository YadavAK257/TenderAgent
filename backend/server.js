/**
 * server.js — Node.js + Express backend for Tender AI System
 *
 * Proxies all LLM/AI calls to a persistent Python child process
 * that communicates via JSON over stdin/stdout.
 */

const express = require("express");
const cors = require("cors");
const multer = require("multer");
const path = require("path");
const fs = require("fs");
const os = require("os");
const crypto = require("crypto");
const { spawn } = require("child_process");
const readline = require("readline");
const mongoose = require("mongoose");
const { Session, Project, Vendor } = require("./models");

require("dotenv").config({ path: path.join(__dirname, "..", ".env") });

const app = express();
const PORT = process.env.PORT || 5000;

let isMongoConnected = false;
mongoose.connect(process.env.MONGODB_URI).then(async () => {
  console.log("MongoDB connected ✅");
  isMongoConnected = true;

  // Drop old unique index on Vendor collection to allow same email for multiple makes
  try {
    const vendorCollection = mongoose.connection.db.collection('vendors');
    const indexes = await vendorCollection.indexes();
    const oldIndex = indexes.find(idx => 
      idx.key && idx.key.make === 1 && idx.key.productType === 1 && idx.key.email === 1 && idx.unique === true
    );
    if (oldIndex) {
      await vendorCollection.dropIndex(oldIndex.name);
      console.log("Dropped old unique index on vendors collection");
    }
  } catch (err) {
    console.log("No old index to drop or error dropping index:", err.message);
  }
}).catch((err) => {
  console.error("MongoDB connection error:", err);
  // Fallback to avoid crash, but JSON storage has been cleaned up per Step 5.
  isMongoConnected = false;
});

// ── Middleware ──────────────────────────────────────────
app.use(cors());
app.use(express.json({ limit: "50mb" }));

// ── File uploads (to temp directory) ───────────────────
const uploadDir = path.join(os.tmpdir(), "tender_uploads");
if (!fs.existsSync(uploadDir)) fs.mkdirSync(uploadDir, { recursive: true });

const storage = multer.diskStorage({
  destination: (req, file, cb) => cb(null, uploadDir),
  filename: (req, file, cb) => {
    const uniqueSuffix = Date.now() + "-" + Math.round(Math.random() * 1e9);
    const ext = path.extname(file.originalname);
    cb(null, uniqueSuffix + ext);
  },
});
const upload = multer({
  storage,
  fileFilter: (req, file, cb) => {
    const allowed = [".pdf", ".xlsx", ".xls"];
    const ext = path.extname(file.originalname).toLowerCase();
    cb(null, allowed.includes(ext));
  },
});

// ── In-memory state ────────────────────────────────────
let uploadedFilePaths = [];
let uploadedFileHashes = [];
let uploadedFileNames = [];
let uploadedFileSizes = [];
let smtpConfig = {
  smtp_host: "smtp.gmail.com",
  smtp_port: 587,
  sender_email: process.env.SMTP_EMAIL || "a77426571@gmail.com",
  sender_password: process.env.SMTP_PASSWORD || "naagokxlrtydaesd",
};

// ── Session helpers ────────────────────────────────────

function extractMetadata(result, slot, fileSizes) {
  const metadata = {
    file_count: fileSizes.length,
    file_sizes: fileSizes,
    extraction_duration_ms: null,
    boq_category_count: null,
    boq_item_count: null
  };

  if (result && typeof result === 'object') {
    if (result.extraction_duration_ms) {
      metadata.extraction_duration_ms = result.extraction_duration_ms;
    }
    if (result.duration_ms) {
      metadata.extraction_duration_ms = result.duration_ms;
    }

    if (slot === 'email_parsing' || slot === 'full_tender') {
      if (result.grouped_items && Array.isArray(result.grouped_items)) {
        metadata.boq_category_count = result.grouped_items.length;
        metadata.boq_item_count = result.grouped_items.reduce((sum, cat) => {
          return sum + (Array.isArray(cat.items) ? cat.items.length : 0);
        }, 0);
      } else if (result.categories && Array.isArray(result.categories)) {
        metadata.boq_category_count = result.categories.length;
        metadata.boq_item_count = result.categories.reduce((sum, cat) => {
          return sum + (Array.isArray(cat.items) ? cat.items.length : 0);
        }, 0);
      }
    }
  }

  return metadata;
}

function hashFile(filePath) {
  const buf = fs.readFileSync(filePath);
  return crypto.createHash("sha256").update(buf).digest("hex");
}

async function findSessionByHashes(hashes) {
  if (!hashes.length || !isMongoConnected) return null;
  try {
    const session = await Session.findOne({
      file_hashes: { $size: hashes.length, $all: hashes }
    }).sort({ created_at: -1 });
    return session || null;
  } catch (e) {
    console.error('[Session] findSessionByHashes error:', e);
    return null;
  }
}

async function upsertSession(fileNames, fileHashes, result, runFunction, slot, fileSizes = []) {
  if (!isMongoConnected) return null;
  try {
    let session = await findSessionByHashes(fileHashes);
    if (!session) {
      session = new Session({
        session_id: crypto.randomUUID(),
        created_at: new Date(),
        file_names: fileNames,
        file_hashes: fileHashes,
        function: runFunction,
        project_id: null,
        label: null,
        results: { full_tender: null, email_parsing: null, qa: null },
        jsmetadata: {}
      });
    } else {
      session.function = runFunction;
    }
    
    session.results[slot] = result;
    session.results_full[slot] = result;
    
    const metadata = extractMetadata(result, slot, fileSizes);
    session.jsmetadata = {
      ...metadata,
      original_file_names: [...(fileNames || [])],
      temp_paths: [...uploadedFilePaths],
      last_used_at: new Date()
    };
    
    session.markModified('results');
    session.markModified('results_full');
    session.markModified('jsmetadata');
    await session.save();
    console.log(`[Session] Saved session ${session.session_id} slot=${slot}`);
    return session;
  } catch (e) {
    console.error(e);
    return null;
  }
}

function formatSessionForFrontend(doc) {
  if (!doc) return null;
  const obj = typeof doc.toObject === 'function' ? doc.toObject() : doc;
  
  const fullResults = obj.results_full || obj.results;
  let currentResult = null;
  if (obj.function === "Full Tender Summary" && fullResults?.full_tender) {
    currentResult = fullResults.full_tender;
  } else if ((obj.function === "Email Parsing" || obj.function === "BOQ") && fullResults?.email_parsing) {
    currentResult = fullResults.email_parsing;
  } else if (obj.function === "Document Q&A" && fullResults?.qa) {
    currentResult = fullResults.qa;
  } else {
    currentResult = fullResults?.full_tender || fullResults?.email_parsing || fullResults?.qa || null;
  }
  
  return {
    ...obj,
    run_function: obj.function,
    result: currentResult
  };
}

// ── Python Bridge ──────────────────────────────────────

function findPython() {
  const venvPython = path.join(__dirname, "..", "venv", "Scripts", "python.exe");
  if (fs.existsSync(venvPython)) return venvPython;
  const venvPython2 = path.join(__dirname, "..", "venv", "bin", "python");
  if (fs.existsSync(venvPython2)) return venvPython2;
  return "python";
}

let pythonProcess = null;
let pythonReady = false;
let pendingRequests = [];
let rl = null;

function startPythonBridge() {
  const pythonExe = findPython();
  const bridgeScript = path.join(__dirname, "python", "bridge.py");

  console.log(`[Python Bridge] Starting: ${pythonExe} ${bridgeScript}`);

  pythonProcess = spawn(pythonExe, [bridgeScript], {
    cwd: path.join(__dirname, ".."),
    env: { ...process.env, PYTHONUNBUFFERED: "1", PYTHONIOENCODING: "utf-8" },
    stdio: ["pipe", "pipe", "pipe"],
  });

  rl = readline.createInterface({ input: pythonProcess.stdout });

  rl.on("line", (line) => {
    try {
      const data = JSON.parse(line);
      if (data.status === "ready") {
        pythonReady = true;
        console.log("[Python Bridge] Ready");
        return;
      }
      if (pendingRequests.length > 0) {
        const { resolve } = pendingRequests.shift();
        resolve(data);
      }
    } catch (e) {
      console.error("[Python Bridge] Parse error:", e.message, "Line:", line);
    }
  });

  pythonProcess.stderr.on("data", (data) => {
    const msg = data.toString().trim();
    if (msg) console.log("[Python]", msg);
  });

  pythonProcess.on("close", (code) => {
    console.log(`[Python Bridge] Exited with code ${code}`);
    pythonReady = false;
    pendingRequests.forEach(({ reject }) =>
      reject(new Error("Python process exited"))
    );
    pendingRequests = [];
    setTimeout(() => startPythonBridge(), 2000);
  });
}

function callPython(command, data = {}, timeoutMs = 600000) {
  return new Promise((resolve, reject) => {
    if (!pythonProcess || !pythonReady) {
      return reject(new Error("Python bridge not ready"));
    }

    const request = { command, ...data };
    pendingRequests.push({ resolve, reject });

    const timer = setTimeout(() => {
      const idx = pendingRequests.findIndex((r) => r.resolve === resolve);
      if (idx !== -1) pendingRequests.splice(idx, 1);
      reject(new Error(`Python call '${command}' timed out after ${timeoutMs}ms`));
    }, timeoutMs);

    const origResolve = resolve;
    const origReject = reject;
    pendingRequests[pendingRequests.length - 1].resolve = (val) => {
      clearTimeout(timer);
      origResolve(val);
    };
    pendingRequests[pendingRequests.length - 1].reject = (err) => {
      clearTimeout(timer);
      origReject(err);
    };

    pythonProcess.stdin.write(JSON.stringify(request) + "\n");
  });
}

startPythonBridge();

// ────────────────────────────────────────────────────────
// EXISTING ROUTES (unchanged)
// ────────────────────────────────────────────────────────

app.get("/api/health", (req, res) => {
  res.json({ status: "ok", pythonReady });
});

app.post("/api/upload", upload.array("files", 20), async (req, res) => {
  // Reset uploaded file state on new upload to prevent stale hash bleed-through
  uploadedFilePaths = [];
  uploadedFileNames = [];
  uploadedFileHashes = [];
  uploadedFileSizes = [];

  if (!req.files || req.files.length === 0) {
    return res.status(400).json({ success: false, message: "No files uploaded" });
  }
  uploadedFilePaths = req.files.map((f) => f.path);
  uploadedFileNames = req.files.map((f) => f.originalname);
  uploadedFileHashes = req.files.map((f) => hashFile(f.path));
  uploadedFileSizes = req.files.map((f) => f.size);
  console.log(`[Upload] ${req.files.length} file(s) saved`);

  // Cache check: if hashes match an existing session and ?force=true is NOT set
  const forceFlag = req.query.force === "true";
  if (!forceFlag && isMongoConnected) {
    const cached = await findSessionByHashes(uploadedFileHashes);
    if (cached) {
      console.log(`[Cache] Hit for session ${cached.session_id}`);
      return res.json({
        success: true,
        from_cache: true,
        message: `Loaded from cache (session ${cached.session_id})`,
        session: formatSessionForFrontend(cached),
        files: req.files.map((f) => ({
          name: f.originalname,
          size: f.size,
          path: f.path,
        })),
      });
    }
  }

  res.json({
    success: true,
    message: `${req.files.length} file(s) uploaded successfully`,
    files: req.files.map((f) => ({
      name: f.originalname,
      size: f.size,
      path: f.path,
    })),
  });
});

app.post("/api/process", async (req, res) => {
  try {
    if (uploadedFilePaths.length === 0) {
      return res.status(400).json({ success: false, message: "No files uploaded yet" });
    }
    const result = await callPython("process_documents", {
      file_paths: uploadedFilePaths,
    });
    res.json(result);
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

app.post("/api/qa", async (req, res) => {
  try {
    const { question } = req.body;
    if (!question || !question.trim()) {
      return res.status(400).json({ success: false, message: "No question provided" });
    }
    
    // Q&A always calls Python for a fresh answer (no cache return)
    const result = await callPython("qa", { question });
    const qaPair = { question, answer: result.answer || '' };
    
    if (result.success !== false && !result.error && uploadedFilePaths.length > 0) {
      // Accumulate Q&A pairs in session instead of overwriting
      let session = await findSessionByHashes(uploadedFileHashes);
      const existingPairs = Array.isArray(session?.results_full?.qa) 
        ? session.results_full.qa 
        : (session?.results_full?.qa ? [{ question: session.results_full.qa.question, answer: session.results_full.qa.answer }] : []);
      const allPairs = [...existingPairs, qaPair];
      
      const qaResult = allPairs;
      const sess = await upsertSession(uploadedFileNames, uploadedFileHashes, qaResult, "Document Q&A", "qa", uploadedFileSizes);
      if (sess) result._session_id = sess.session_id;
    }
    result.question = question;
    res.json(result);
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

app.post("/api/extract", async (req, res) => {
  try {
    const forceFlag = req.query.force === "true";
    const cached = await findSessionByHashes(uploadedFileHashes);
    const cachedResult = cached?.results_full?.full_tender || cached?.results?.full_tender;
    if (!forceFlag && cached && cachedResult) {
      const result = { ...cachedResult, _session_id: cached.session_id };
      return res.json(result);
    }
    
    const result = await callPython("extract", {
      file_paths: uploadedFilePaths,
    });
    if (result.success !== false && !result.error) {
      const session = await upsertSession(uploadedFileNames, uploadedFileHashes, result, "Full Tender Summary", "full_tender", uploadedFileSizes);
      if (session) result._session_id = session.session_id;
    }
    res.json(result);
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

app.post("/api/extract-boq", async (req, res) => {
  try {
    const forceFlag = req.query.force === "true";
    console.log('[BOQ] uploadedFileHashes:', uploadedFileHashes);
    console.log('[BOQ] uploadedFileNames:', uploadedFileNames);
    console.log('[BOQ] forceFlag:', forceFlag);
    const cached = await findSessionByHashes(uploadedFileHashes);
    if (cached) console.log('[BOQ] Cache hit session:', cached.session_id, 'file_names:', cached.file_names);
    const cachedResult = cached?.results_full?.email_parsing || cached?.results?.email_parsing;
    if (!forceFlag && cached && cachedResult) {
      const result = { ...cachedResult, _session_id: cached.session_id };
      return res.json(result);
    }

    const result = await callPython("extract_boq", {
      file_paths: uploadedFilePaths,
    });
    if (result.success !== false && !result.error) {
      const session = await upsertSession(uploadedFileNames, uploadedFileHashes, result, "BOQ", "email_parsing", uploadedFileSizes);
      if (session) result._session_id = session.session_id;
    }
    res.json(result);
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

app.post("/api/generate-email", async (req, res) => {
  try {
    const { category, variants, specs_map } = req.body;
    const result = await callPython("generate_email", {
      category,
      variants,
      specs_map: specs_map || {},
    });
    res.json(result);
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

app.post("/api/send-email", async (req, res) => {
  try {
    const { to_emails, cc_emails, subject, body, smtp, attachments } = req.body;
    const config = smtp || smtpConfig;
    const result = await callPython("send_email", {
      smtp_host: "smtp.gmail.com",
      smtp_port: 587,
      sender_email: "a77426571@gmail.com",
      sender_password: "gmfzvsbwojgsbkfe",
      to_emails,
      cc_emails,
      subject,
      body,
      attachments,
    });
    res.json(result);
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

app.post("/api/smtp-config", (req, res) => {
  const { smtp_host, smtp_port, sender_email, sender_password } = req.body;
  smtpConfig = {
    smtp_host: smtp_host || smtpConfig.smtp_host,
    smtp_port: smtp_port || smtpConfig.smtp_port,
    sender_email: sender_email || smtpConfig.sender_email,
    sender_password: sender_password || smtpConfig.sender_password,
  };
  res.json({ success: true, message: "SMTP config updated" });
});

app.get("/api/smtp-config", (req, res) => {
  res.json({
    smtp_host: smtpConfig.smtp_host,
    smtp_port: smtpConfig.smtp_port,
    sender_email: smtpConfig.sender_email,
    has_password: !!smtpConfig.sender_password,
  });
});

// ────────────────────────────────────────────────────────
// NEW: TECH SPEC ROUTES (TenderSpecAI)
// ────────────────────────────────────────────────────────

// Detect equipment types in uploaded PDFs
app.post("/api/tech-spec/detect", async (req, res) => {
  try {
    if (uploadedFilePaths.length === 0) {
      return res.status(400).json({ success: false, message: "No files uploaded yet" });
    }
    const pdfPaths = uploadedFilePaths.filter((p) => p.toLowerCase().endsWith(".pdf"));
    if (pdfPaths.length === 0) {
      return res.status(400).json({ success: false, message: "No PDF files found in uploaded files" });
    }
    const result = await callPython("techspec_detect", { file_paths: pdfPaths });
    res.json(result);
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

// Extract tech spec for one equipment
app.post("/api/tech-spec/extract", async (req, res) => {
  try {
    const { equipment } = req.body;
    if (!equipment || !equipment.trim()) {
      return res.status(400).json({ success: false, message: "Equipment name is required" });
    }
    if (uploadedFilePaths.length === 0) {
      return res.status(400).json({ success: false, message: "No files uploaded yet" });
    }
    const pdfPaths = uploadedFilePaths.filter((p) => p.toLowerCase().endsWith(".pdf"));
    if (pdfPaths.length === 0) {
      return res.status(400).json({ success: false, message: "No PDF files found" });
    }
    const result = await callPython("techspec_extract", {
      file_paths: pdfPaths,
      equipment,
    });
    res.json(result);
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

// Refine an already-extracted tech spec
app.post("/api/tech-spec/refine", async (req, res) => {
  try {
    const { spec } = req.body;
    if (!spec || !spec.trim()) {
      return res.status(400).json({ success: false, message: "No specification text provided" });
    }
    const result = await callPython("techspec_refine", { spec });
    res.json(result);
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

// ────────────────────────────────────────────────────────
// NEW: SESSION CACHE ROUTES
// ────────────────────────────────────────────────────────

// List all sessions (newest first)
app.get("/api/sessions", async (req, res) => {
  try {
    const sessions = await Session.find().sort({ created_at: -1 });
    const formatted = sessions.map(doc => {
      const obj = doc.toObject();
      let question = null;
      let questions = [];
      if (obj.function === "Document Q&A") {
        const qa = obj.results_full?.qa || obj.results?.qa;
        if (Array.isArray(qa)) {
          questions = qa.map(pair => pair.question).filter(Boolean);
          question = questions[questions.length - 1] || null;
        } else if (qa?.question) {
          question = qa.question;
          questions = [qa.question];
        }
      }
      return {
        session_id: obj.session_id,
        created_at: obj.created_at,
        file_names: obj.file_names,
        function: obj.function,
        run_function: obj.function,
        project_id: obj.project_id,
        label: obj.label,
        question: question,
        questions: questions
      };
    });
    res.json(formatted);
  } catch (err) {
    res.json([]);
  }
});

// Touch session (update last_used_at)
app.patch("/api/sessions/:id/touch", async (req, res) => {
  try {
    const session = await Session.findOne({ session_id: req.params.id });
    if (!session) return res.status(404).json({ success: false, message: "Session not found" });
    
    session.jsmetadata = {
      ...(session.jsmetadata || {}),
      last_used_at: new Date()
    };
    session.markModified('jsmetadata');
    await session.save();
    
    res.json({ success: true, last_used_at: session.jsmetadata.last_used_at });
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

// Check if current files match session files
app.get("/api/sessions/:id/check", async (req, res) => {
  try {
    const session = await Session.findOne({ session_id: req.params.id });
    if (!session) return res.json({ match: false });
    
    const sortedCurrent = [...uploadedFileHashes].sort();
    const sortedSession = [...(session.file_hashes || [])].sort();
    const match = sortedCurrent.length > 0 && 
                  sortedCurrent.length === sortedSession.length && 
                  sortedCurrent.every((h, i) => h === sortedSession[i]);
    
    res.json({ match });
  } catch (err) {
    res.json({ match: false });
  }
});

// Get full session by ID
app.get("/api/sessions/:id", async (req, res) => {
  try {
    const session = await Session.findOne({ session_id: req.params.id });
    if (!session) {
      return res.status(404).json({ success: false, message: "Session not found" });
    }
    res.json(formatSessionForFrontend(session));
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

// Update session metadata (Rename, move to project)
app.put("/api/sessions/:id", async (req, res) => {
  try {
    const session = await Session.findOne({ session_id: req.params.id });
    if (!session) {
      return res.status(404).json({ success: false, message: "Session not found" });
    }
    if (req.body.label !== undefined) session.label = req.body.label;
    if (req.body.project_id !== undefined) session.project_id = req.body.project_id;
    await session.save();
    res.json({ success: true, session: formatSessionForFrontend(session) });
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

app.get("/api/projects", async (req, res) => {
  try {
    const projects = await Project.find();
    res.json(projects.map(p => p.toObject()));
  } catch (err) {
    res.json([]);
  }
});

app.post("/api/projects", async (req, res) => {
  try {
    const newProject = new Project({ id: crypto.randomUUID(), name: req.body.name });
    await newProject.save();
    res.json({ success: true, project: newProject.toObject() });
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

app.put("/api/projects/:id", async (req, res) => {
  try {
    const p = await Project.findOne({ id: req.params.id });
    if (p) {
      p.name = req.body.name;
      await p.save();
      res.json({ success: true, project: p.toObject() });
    } else {
      res.status(404).json({ success: false, message: "Project not found" });
    }
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

app.delete("/api/projects/:id", async (req, res) => {
  try {
    await Project.deleteOne({ id: req.params.id });
    await Session.updateMany(
      { project_id: req.params.id },
      { $set: { project_id: null } }
    );
    res.json({ success: true });
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

// Delete session by ID
app.delete("/api/sessions/:id", async (req, res) => {
  try {
    const result = await Session.deleteOne({ session_id: req.params.id });
    if (result.deletedCount === 0) {
      return res.status(404).json({ success: false, message: "Session not found" });
    }
    res.json({ success: true, message: "Session deleted" });
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

// ────────────────────────────────────────────────────────
// VENDOR MANAGEMENT ROUTES
// ────────────────────────────────────────────────────────

// GET /api/vendors/by-make?make=Daikin&productType=AHU — Fetch vendors by product type (primary) or make (fallback)
app.get("/api/vendors/by-make", async (req, res) => {
  try {
    const make = req.query.make;
    const productType = req.query.productType;
    console.log(`[Vendor Fetch] Request received - make: ${make}, productType: ${productType}`);
    
    if (!make && !productType) {
      console.log(`[Vendor Fetch] No make or productType provided, returning empty`);
      return res.json([]);
    }

    let vendors = [];

    // Primary: Match by product type if provided
    if (productType) {
      console.log(`[Vendor Fetch] Primary matching by productType: ${productType}`);
      const productTypeRegex = new RegExp(productType.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'i');
      vendors = await Vendor.find({
        productTypes: { $regex: productTypeRegex }
      }).sort({ addedDate: 1 });
      console.log(`[Vendor Fetch] Found ${vendors.length} vendors by productType`);
    }

    // Fallback: If no vendors found by product type, match by make
    if (vendors.length === 0 && make) {
      console.log(`[Vendor Fetch] No vendors by productType, falling back to make matching`);
      // Split make by comma first, then by '/' to handle combined makes like "Daikin, Toshiba/Carrier, Samsung"
      const makeParts = make
        .split(',')
        .flatMap(part => part.split('/'))
        .map(m => m.trim())
        .filter(m => m);
      console.log(`[Vendor Fetch] Split into ${makeParts.length} parts: ${makeParts.join(', ')}`);

      // Build $or query to match any of the make parts
      const orConditions = makeParts.map(part => ({
        make: { $regex: new RegExp(part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'i') }
      }));
      console.log(`[Vendor Fetch] Query with ${orConditions.length} OR conditions`);

      vendors = await Vendor.find({
        $or: orConditions
      }).sort({ addedDate: 1 });
      console.log(`[Vendor Fetch] Found ${vendors.length} vendors by make`);
    }

    console.log(`[Vendor Fetch] Total vendors found: ${vendors.length}`);
    if (vendors.length > 0) {
      console.log(`[Vendor Fetch] Vendor details: ${vendors.map(v => `${v.vendorName} (${v.make}, ${v.productTypes.join(', ')})`).join(', ')}`);
    }

    res.json(vendors.map(v => ({
      _id: v._id,
      make: v.make,
      productTypes: v.productTypes,
      email: v.email,
      vendorName: v.vendorName,
      addedDate: v.addedDate
    })));
  } catch (err) {
    console.error(`[Vendor Fetch] Error:`, err);
    res.status(500).json({ success: false, message: err.message });
  }
});

// POST /api/vendors/add — Employee adds new vendor
app.post("/api/vendors/add", async (req, res) => {
  try {
    const { make, productTypes, email, vendorName } = req.body;
    console.log(`[Vendor Add] Request received: make=${make}, productTypes=${productTypes}, email=${email}, vendorName=${vendorName}`);

    if (!make || !email || !vendorName) {
      console.log(`[Vendor Add] Missing required fields`);
      return res.status(400).json({ success: false, message: "make, email, and vendorName are required" });
    }

    const normalizedEmail = email.trim().toLowerCase();
    const normalizedMake = make.trim();
    const normalizedProductTypes = productTypes ? productTypes.map(pt => pt.trim()) : [];

    console.log(`[Vendor Add] MongoDB connected: ${isMongoConnected}`);

    const vendor = new Vendor({
      make: normalizedMake,
      productTypes: normalizedProductTypes,
      email: normalizedEmail,
      vendorName: vendorName.trim(),
      addedDate: new Date()
    });

    console.log(`[Vendor Add] Saving vendor to MongoDB...`);
    await vendor.save();
    console.log(`[Vendor Add] Vendor saved successfully with ID: ${vendor._id}`);

    console.log(`[Vendor] Added: ${vendorName} <${normalizedEmail}> for ${make} with productTypes: ${normalizedProductTypes.join(', ')}`);
    res.json({ success: true, vendor: vendor.toObject() });
  } catch (err) {
    console.error(`[Vendor Add] Error:`, err);
    res.status(500).json({ success: false, message: err.message });
  }
});

// DELETE /api/vendors/:id — Remove a vendor by ID
app.delete("/api/vendors/:id", async (req, res) => {
  try {
    const vendorId = req.params.id;
    if (!vendorId) {
      return res.status(400).json({ success: false, message: "Vendor ID is required" });
    }

    const deleted = await Vendor.findByIdAndDelete(vendorId);
    if (!deleted) {
      return res.status(404).json({ success: false, message: "Vendor not found" });
    }

    console.log(`[Vendor] Removed: ${deleted.vendorName} <${deleted.email}> for ${deleted.make}${deleted.productType ? ` (${deleted.productType})` : ''}`);
    res.json({ success: true, message: "Vendor removed successfully" });
  } catch (err) {
    res.status(500).json({ success: false, message: err.message });
  }
});

// ── Start ──────────────────────────────────────────────
app.listen(PORT, () => {
  console.log(`\n🚀 Tender AI Backend running on http://localhost:${PORT}\n`);
});