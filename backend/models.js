const mongoose = require('mongoose');

const SessionSchema = new mongoose.Schema({
  session_id: { type: String, unique: true },
  created_at: { type: Date, default: Date.now },
  file_names: [String],
  file_hashes: [String],
  project_id: { type: String, default: null },
  function: String,
  label: { type: String, default: null },
  results: {
    full_tender: { type: mongoose.Schema.Types.Mixed, default: null },
    email_parsing: { type: mongoose.Schema.Types.Mixed, default: null },
    qa: { type: mongoose.Schema.Types.Mixed, default: null }
  },
  results_full: {
    full_tender: { type: mongoose.Schema.Types.Mixed, default: null },
    email_parsing: { type: mongoose.Schema.Types.Mixed, default: null },
    qa: { type: mongoose.Schema.Types.Mixed, default: null }
  },
  jsmetadata: {
    file_count: Number,
    file_sizes: [Number],
    extraction_duration_ms: Number,
    boq_category_count: Number,
    boq_item_count: Number
  }
});

const ProjectSchema = new mongoose.Schema({
  id: { type: String, unique: true },
  name: String,
  created_at: { type: Date, default: Date.now }
});

const VendorSchema = new mongoose.Schema({
  make:        { type: String, required: true },
  productTypes: { type: [String], required: true },
  email:       { type: String, required: true },
  vendorName:  { type: String, required: true },
  addedDate:   { type: Date, default: Date.now }
});

const Session = mongoose.model('Session', SessionSchema);
const Project = mongoose.model('Project', ProjectSchema);
const Vendor  = mongoose.model('Vendor', VendorSchema);

module.exports = { Session, Project, Vendor };
