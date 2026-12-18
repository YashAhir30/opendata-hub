import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Upload, FileCode, CheckCircle2, AlertTriangle, ListFilter, Play, Loader2, Search, Globe, Database, Key } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export default function UploadDataset() {
  const { getHeaders, api_url } = useAuth();
  const navigate = useNavigate();

  // Form states
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [visibility, setVisibility] = useState('PRIVATE');
  const [file, setFile] = useState(null);

  // Flow management
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  // ZIP handling
  const [zipFiles, setZipFiles] = useState([]);
  const [selectedZipFile, setSelectedZipFile] = useState('');
  const [uploadedDatasetId, setUploadedDatasetId] = useState(null);

  // Processing & Polling
  const [processingDatasetId, setProcessingDatasetId] = useState(null);
  const [processingStatus, setProcessingStatus] = useState('');
  const [duplicateWarning, setDuplicateWarning] = useState(false);

  // Poll dataset processing status
  useEffect(() => {
    let timer;
    if (processingDatasetId) {
      timer = setInterval(async () => {
        try {
          const res = await fetch(`${api_url}/api/uploads/${processingDatasetId}/status`, {
            headers: getHeaders()
          });
          if (res.ok) {
            const data = await res.json();
            setProcessingStatus(data.status);

            if (data.status === 'SUCCESS') {
              clearInterval(timer);
              setTimeout(() => {
                navigate(`/datasets/${processingDatasetId}`);
              }, 1500);
            } else if (data.status === 'FAILED') {
              clearInterval(timer);
              setError(data.error_message || 'Background processing failed.');
              setLoading(false);
            }
          }
        } catch (err) {
          console.error("Error polling processing status:", err);
        }
      }, 2000);
    }
    return () => clearInterval(timer);
  }, [processingDatasetId]);

  const handleFileChange = (e) => {
    if (e.target.files && e.target.files.length > 0) {
      const selected = e.target.files[0];
      setFile(selected);
      // Auto-fill name if blank
      if (!name) {
        setName(selected.name.replace(/\.[^/.]+$/, ""));
      }
    }
  };

  const handleUpload = async (e) => {
    e.preventDefault();
    if (!file) {
      setError('Please select a file to upload.');
      return;
    }

    setError('');
    setLoading(true);
    setDuplicateWarning(false);

    const formData = new FormData();
    formData.append('file', file);
    formData.append('name', name);
    formData.append('description', description);
    formData.append('visibility', visibility);

    try {
      const res = await fetch(`${api_url}/api/uploads`, {
        method: 'POST',
        headers: getHeaders(), // No content-type header for boundary uploads
        body: formData
      });

      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Upload failed');
      }

      const data = await res.json();

      if (data.duplicate_warning) {
        setDuplicateWarning(true);
      }

      if (data.status === 'ZIP_UPLOADED') {
        setUploadedDatasetId(data.dataset_id);
        setZipFiles(data.files);
        if (data.files.length > 0) {
          setSelectedZipFile(data.files[0]);
        }
      } else if (data.status === 'PROCESSING') {
        setProcessingDatasetId(data.dataset_id);
        setProcessingStatus('PROCESSING');
      }
    } catch (err) {
      setError(err.message || 'API connection failed');
      setLoading(false);
    }
  };

  const handleSelectZipFile = async () => {
    if (!selectedZipFile || !uploadedDatasetId) return;
    setError('');

    try {
      const res = await fetch(`${api_url}/api/uploads/${uploadedDatasetId}/select-file`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getHeaders()
        },
        body: JSON.stringify({ file_path: selectedZipFile })
      });

      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Failed to select ZIP file');
      }

      const data = await res.json();
      setProcessingDatasetId(data.dataset_id);
      setProcessingStatus('PROCESSING');
      setZipFiles([]); // Clear zip step
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div style={{ maxWidth: 800, margin: '0 auto', width: '100%' }}>
      <div className="page-header">
        <div>
          <h2 className="page-title">Ingest & Upload</h2>
          <p className="page-subtitle">Find data from trusted public sources, or upload your own CSV, Excel, PDF (with tables), or ZIP files.</p>
        </div>
      </div>

      {/* Find public data (search + collect) */}
      <PublicDataSearch api_url={api_url} getHeaders={getHeaders} navigate={navigate} />

      <div className="glass-card" style={{ marginTop: 24 }}>
        <h3 style={{ fontSize: 16, fontWeight: 700, marginBottom: 4, display: 'flex', alignItems: 'center', gap: 8 }}>
          <Upload size={18} /> Upload your own file
        </h3>
        <p style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 16 }}>CSV, Excel (XLSX), PDF with tables, or ZIP — we auto-clean and structure it.</p>

        {error && (
          <div style={{
            background: 'rgba(255, 23, 68, 0.1)',
            border: '1px solid var(--danger)',
            color: '#ff4d6d',
            padding: 16,
            borderRadius: 'var(--radius-md)',
            marginBottom: 20
          }}>
            {error}
          </div>
        )}

        {duplicateWarning && (
          <div style={{
            background: 'rgba(255, 234, 0, 0.08)',
            border: '1px solid var(--warning)',
            color: '#ffd60a',
            padding: 16,
            borderRadius: 'var(--radius-md)',
            marginBottom: 20,
            display: 'flex',
            alignItems: 'center',
            gap: 12
          }}>
            <AlertTriangle size={20} />
            <div>
              <strong>Duplicate File Warning:</strong> A dataset containing the exact same file checksum already exists in the system.
            </div>
          </div>
        )}

        {/* Phase 1: Upload Form */}
        {!processingDatasetId && zipFiles.length === 0 && (
          <form onSubmit={handleUpload} style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
            {/* Dropzone */}
            <div style={{
              border: '2px dashed var(--border-color)',
              borderRadius: 'var(--radius-lg)',
              padding: '40px 20px',
              textAlign: 'center',
              cursor: 'pointer',
              background: 'rgba(0, 0, 0, 0.1)',
              transition: 'var(--transition-smooth)'
            }} onClick={() => document.getElementById('file-picker').click()}>
              <input
                id="file-picker"
                type="file"
                accept=".csv,.xlsx,.xls,.pdf,.zip"
                onChange={handleFileChange}
                style={{ display: 'none' }}
              />
              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12 }}>
                <div style={{
                  background: 'rgba(124, 77, 255, 0.05)',
                  padding: 16,
                  borderRadius: '50%',
                  color: 'var(--primary)'
                }}>
                  <Upload size={32} />
                </div>
                <div>
                  <h4 style={{ fontWeight: 600, fontSize: 15 }}>
                    {file ? file.name : "Select or drag file here"}
                  </h4>
                  <p style={{ color: 'var(--text-secondary)', fontSize: 12, marginTop: 4 }}>
                    Supports CSV, Excel (XLSX), PDF (with tables), or ZIP archives up to 100MB
                  </p>
                </div>
              </div>
            </div>

            <div className="form-group">
              <label className="form-label">Dataset Name</label>
              <input
                type="text"
                required
                value={name}
                onChange={e => setName(e.target.value)}
                placeholder="Name your analytical workspace"
                className="input-field"
              />
            </div>

            <div className="form-group">
              <label className="form-label">Description (Optional)</label>
              <textarea
                value={description}
                onChange={e => setDescription(e.target.value)}
                placeholder="Summarize the dataset purpose or origin..."
                className="input-field"
                rows={3}
                style={{ resize: 'none', fontFamily: 'inherit' }}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Visibility Controls</label>
              <select
                value={visibility}
                onChange={e => setVisibility(e.target.value)}
                className="input-field"
                style={{ background: 'rgba(0, 0, 0, 0.3)' }}
              >
                <option value="PRIVATE">Private (Only you & system administrators)</option>
                <option value="PUBLIC">Public (Visible to guests & explore feeds)</option>
              </select>
            </div>

            <button
              type="submit"
              disabled={loading || !file}
              className="btn btn-primary"
              style={{ width: '100%', height: 44, marginTop: 8 }}
            >
              {loading ? <div className="spinner" /> : <span>Upload & Process</span>}
            </button>
          </form>
        )}

        {/* Phase 2: ZIP File Selection */}
        {zipFiles.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <div style={{ color: 'var(--secondary)' }}><ListFilter size={24} /></div>
              <div>
                <h4 style={{ fontWeight: 700, fontSize: 16 }}>Select target file inside ZIP</h4>
                <p style={{ color: 'var(--text-secondary)', fontSize: 12 }}>Choose the structured dataset sheet to extract into the SQL database.</p>
              </div>
            </div>

            <div className="form-group">
              <label className="form-label">ZIP Contents</label>
              <select
                value={selectedZipFile}
                onChange={e => setSelectedZipFile(e.target.value)}
                className="input-field"
                style={{ background: 'rgba(0, 0, 0, 0.3)' }}
              >
                {zipFiles.map(path => (
                  <option key={path} value={path}>{path}</option>
                ))}
              </select>
            </div>

            <button
              onClick={handleSelectZipFile}
              className="btn btn-primary"
              style={{ width: '100%', gap: 10 }}
            >
              <Play size={16} />
              <span>Process Selection</span>
            </button>
          </div>
        )}

        {/* Phase 3: Processing & Polling */}
        {processingStatus && (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 24, padding: '40px 0' }}>
            {processingStatus === 'PROCESSING' ? (
              <>
                <Loader2 size={48} className="spinner" style={{ color: 'var(--primary)' }} />
                <div style={{ textAlign: 'center', display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <h4 style={{ fontWeight: 700, fontSize: 18 }}>Analyzing Data Schema</h4>
                  <p style={{ color: 'var(--text-secondary)', fontSize: 13 }}>
                    Parsing types, removing duplicate records, and creating PostgreSQL tables...
                  </p>
                </div>
                {/* Visual loading bar */}
                <div style={{
                  width: '100%',
                  maxWidth: 320,
                  height: 6,
                  background: 'rgba(255, 255, 255, 0.05)',
                  borderRadius: 10,
                  overflow: 'hidden'
                }}>
                  <div style={{
                    height: '100%',
                    background: 'var(--primary)',
                    borderRadius: 10,
                    width: '65%'
                  }} className="pulse-glow" />
                </div>
              </>
            ) : processingStatus === 'SUCCESS' ? (
              <>
                <CheckCircle2 size={48} style={{ color: 'var(--success)' }} />
                <div style={{ textAlign: 'center', display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <h4 style={{ fontWeight: 700, fontSize: 18, color: 'var(--success)' }}>Ingestion Successful!</h4>
                  <p style={{ color: 'var(--text-secondary)', fontSize: 13 }}>
                    Data successfully structured. Redirecting to workspace details page...
                  </p>
                </div>
              </>
            ) : null}
          </div>
        )}
      </div>
    </div>
  );
}

// ---- Find & collect data from trusted public sources ----
function PublicDataSearch({ api_url, getHeaders, navigate }) {
  const [q, setQ] = useState('');
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState(null); // {type:'info'|'ok'|'err', text}

  const search = async (e) => {
    e?.preventDefault();
    if (!q.trim() || loading) return;
    setLoading(true); setStatus(null); setResults(null);
    try {
      const r = await fetch(`${api_url}/api/ai/search`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', ...getHeaders() },
        body: JSON.stringify({ question: q.trim() }),
      });
      const d = await r.json();
      setResults(r.ok ? (d.results || []) : []);
      if (r.ok && (!d.results || d.results.length === 0))
        setStatus({ type: 'info', text: `No public dataset matched "${q}". Try a country + topic (e.g. "GDP of Japan"), or upload your own file below.` });
    } catch { setStatus({ type: 'err', text: 'Search failed — is the backend running?' }); }
    finally { setLoading(false); }
  };

  const fetchRaw = async () => {
    const r = await fetch(`${api_url}/api/datasets`, { headers: getHeaders() });
    const d = r.ok ? await r.json() : [];
    return (Array.isArray(d) ? d : d.data || []);
  };

  const collect = async (opt) => {
    setLoading(true);
    setStatus({ type: 'info', text: `Importing "${opt.dataset_name}"… this can take a few seconds.` });
    try {
      const before = await fetchRaw();
      const maxBefore = before.reduce((m, d) => Math.max(m, d.id), 0);
      const r = await fetch(`${api_url}/api/ingestion/trigger`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', ...getHeaders() },
        body: JSON.stringify({ source_type: opt.source_type, dataset_name: opt.dataset_name, options: { indicator: opt.indicator } }),
      });
      if (!r.ok) { const e = await r.json().catch(() => ({})); setStatus({ type: 'err', text: `Couldn't start import: ${e.detail || 'error'}` }); setLoading(false); return; }
      let done = false;
      for (let i = 0; i < 18 && !done; i++) {
        await new Promise(res => setTimeout(res, 3000));
        const now = await fetchRaw();
        const fresh = now.filter(d => d.id > maxBefore).sort((a, b) => b.id - a.id)[0];
        if (!fresh) continue;
        if (fresh.status === 'SUCCESS') { setStatus({ type: 'ok', text: `✅ Imported "${fresh.name}" (${fresh.row_count} rows). Open it in the AI Assistant to analyze.`, dsId: fresh.id }); done = true; }
        else if (fresh.status === 'FAILED') { setStatus({ type: 'err', text: `Import failed — the source API (${String(opt.source_type).replace(/_/g, ' ')}) was unavailable. Please try again.` }); done = true; }
      }
      if (!done) setStatus({ type: 'info', text: `Still importing "${opt.dataset_name}" — it'll appear in Data Explorer shortly.` });
    } catch { setStatus({ type: 'err', text: 'Network error during import.' }); }
    finally { setLoading(false); }
  };

  return (
    <div className="glass-card" style={{ marginTop: 24 }}>
      <h3 style={{ fontSize: 16, fontWeight: 700, marginBottom: 4, display: 'flex', alignItems: 'center', gap: 8 }}>
        <Globe size={18} /> Find data from public sources
      </h3>
      <p style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 14 }}>
        Search trusted sources (World Bank, Data.gov.in). Try "population of Nigeria", "GDP of Japan", "CO2 emissions".
      </p>
      <form onSubmit={search} style={{ display: 'flex', gap: 10, marginBottom: 14 }}>
        <div style={{ position: 'relative', flex: 1 }}>
          <Search size={15} style={{ position: 'absolute', left: 12, top: 12, color: 'var(--text-secondary)' }} />
          <input value={q} onChange={e => setQ(e.target.value)} placeholder="Search for a dataset…" className="input-field"
            style={{ width: '100%', padding: '11px 14px 11px 36px', fontSize: 13, background: 'rgba(0,0,0,0.3)', borderRadius: 10 }} />
        </div>
        <button type="submit" disabled={loading || !q.trim()} className="btn btn-primary" style={{ padding: '0 20px', borderRadius: 10, display: 'flex', alignItems: 'center', gap: 6 }}>
          {loading ? <Loader2 size={15} className="spin" /> : <Search size={15} />} Search
        </button>
      </form>

      {status && (
        <div style={{ fontSize: 13, padding: '10px 12px', borderRadius: 8, marginBottom: 12,
          background: status.type === 'ok' ? 'rgba(0,230,118,0.08)' : status.type === 'err' ? 'rgba(255,82,82,0.08)' : 'rgba(0,176,255,0.08)',
          border: `1px solid ${status.type === 'ok' ? 'rgba(0,230,118,0.3)' : status.type === 'err' ? 'rgba(255,82,82,0.3)' : 'rgba(0,176,255,0.25)'}`,
          color: status.type === 'ok' ? '#00e676' : status.type === 'err' ? '#ff5252' : '#00b0ff', display: 'flex', alignItems: 'center', gap: 10, justifyContent: 'space-between' }}>
          <span>{status.text}</span>
          {status.dsId && <button onClick={() => navigate('/ai')} style={{ fontSize: 12, fontWeight: 600, padding: '5px 12px', borderRadius: 7, cursor: 'pointer', background: 'rgba(124,77,255,0.2)', border: '1px solid rgba(124,77,255,0.4)', color: '#b39dff', whiteSpace: 'nowrap' }}>Analyze →</button>}
        </div>
      )}

      {results && results.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {results.map((o, i) => (
            <div key={i} style={{ background: 'rgba(124,77,255,0.06)', border: '1px solid var(--border-color)', borderRadius: 10, padding: 14, display: 'flex', alignItems: 'center', gap: 12 }}>
              <div style={{ flex: 1 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                  <span style={{ fontSize: 9, fontWeight: 800, color: '#fff', textTransform: 'uppercase', background: 'linear-gradient(135deg,#7c4dff,#00e5ff)', padding: '2px 8px', borderRadius: 4 }}>{String(o.source_type).replace(/_/g, ' ')}</span>
                  {String(o.requires_key) === 'true' && <span style={{ fontSize: 9, color: '#ffea00' }}>🔑 key required</span>}
                </div>
                <div style={{ fontSize: 14, fontWeight: 700 }}>{o.dataset_name}</div>
                {o.description && <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 2 }}>{o.description}</div>}
              </div>
              {String(o.requires_key) === 'true'
                ? <button onClick={() => navigate('/settings')} style={{ fontSize: 12, fontWeight: 600, padding: '9px 14px', borderRadius: 8, cursor: 'pointer', background: 'rgba(255,234,0,0.15)', border: '1px solid rgba(255,234,0,0.3)', color: '#ffea00', display: 'flex', alignItems: 'center', gap: 6, whiteSpace: 'nowrap' }}><Key size={13} /> Connect key</button>
                : <button onClick={() => collect(o)} disabled={loading} className="btn btn-primary" style={{ padding: '9px 16px', borderRadius: 8, display: 'flex', alignItems: 'center', gap: 6, whiteSpace: 'nowrap' }}><Database size={14} /> Collect & Ingest</button>}
            </div>
          ))}
        </div>
      )}
      <style>{`.spin{animation:spin 1s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}`}</style>
    </div>
  );
}
