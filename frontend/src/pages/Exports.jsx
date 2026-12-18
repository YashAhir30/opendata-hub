import React, { useEffect, useState } from 'react';
import { FileText, FileSpreadsheet, FolderArchive, Download, Loader2, RefreshCw } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export default function Exports() {
  const { getHeaders, api_url } = useAuth();
  const [exports, setExports] = useState([]);
  const [loading, setLoading] = useState(true);

  const fetchExports = async () => {
    try {
      const res = await fetch(`${api_url}/api/exports`, {
        headers: getHeaders()
      });
      if (res.ok) {
        setExports(await res.json());
      }
    } catch (err) {
      console.error("Failed to load exports list:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchExports();
    // Auto-poll exports page every 5s in case some are pending
    const timer = setInterval(fetchExports, 5000);
    return () => clearInterval(timer);
  }, []);

  const getExportIcon = (type) => {
    if (type === 'XLSX') return <FileSpreadsheet size={24} style={{ color: 'var(--success)' }} />;
    if (type === 'PDF') return <FileText size={24} style={{ color: '#ff4d6d' }} />;
    return <FolderArchive size={24} style={{ color: 'var(--info)' }} />;
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      <div className="page-header">
        <div>
          <h2 className="page-title">Exports Manager</h2>
          <p className="page-subtitle">Download compiled PDF summaries, multi-sheet Excel workbooks, and ZIP packages.</p>
        </div>
        <button className="btn btn-secondary" onClick={fetchExports} style={{ padding: 10 }}>
          <RefreshCw size={16} />
        </button>
      </div>

      {loading ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: '45px 0' }}>
          <div className="spinner" />
        </div>
      ) : exports.length === 0 ? (
        <div className="glass-card" style={{
          padding: '60px 20px',
          textAlign: 'center',
          color: 'var(--text-secondary)'
        }}>
          <FolderArchive size={40} style={{ color: 'var(--text-muted)', marginBottom: 12 }} />
          <h4 style={{ fontWeight: 600, fontSize: 16 }}>No exports generated</h4>
          <p style={{ fontSize: 13, marginTop: 4 }}>Go to any dataset details page to trigger PDF or Excel compilation.</p>
        </div>
      ) : (
        <div style={{
          display: 'flex',
          flexDirection: 'column',
          gap: 16
        }}>
          {exports.map(exp => (
            <div key={exp.id} className="glass-card" style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              padding: '16px 24px',
              background: 'rgba(255,255,255,0.015)'
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
                <div style={{
                  background: 'rgba(255,255,255,0.03)',
                  border: '1px solid var(--border-color)',
                  padding: 10,
                  borderRadius: 'var(--radius-md)',
                  display: 'flex'
                }}>
                  {getExportIcon(exp.export_type)}
                </div>
                <div>
                  <h4 style={{ fontWeight: 700, fontSize: 14 }}>
                    {exp.export_type} Report Package
                  </h4>
                  <p style={{ fontSize: 11, color: 'var(--text-secondary)', marginTop: 4 }}>
                    Created on {new Date(exp.created_at).toLocaleString()}
                  </p>
                </div>
              </div>

              {/* Status controls */}
              <div>
                {exp.status === 'PENDING' ? (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--warning)', fontSize: 13, fontWeight: 500 }}>
                    <Loader2 size={16} className="spinner" />
                    <span>Compiling...</span>
                  </div>
                ) : exp.status === 'FAILED' ? (
                  <span style={{ color: 'var(--danger)', fontSize: 13, fontWeight: 600 }}>Failed</span>
                ) : (
                  <a
                    href={`${api_url}/api/uploads/download?path=${exp.storage_path}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn btn-primary"
                    style={{ padding: '8px 16px', fontSize: 12, textDecoration: 'none' }}
                  >
                    <Download size={14} />
                    <span>Download</span>
                  </a>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
