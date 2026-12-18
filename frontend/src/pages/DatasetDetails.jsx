import React, { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  Play,
  BarChart2,
  Trash2,
  Download,
  Calendar,
  Heart,
  CheckCircle,
  FileSpreadsheet,
  FileText,
  AlertTriangle,
  FolderArchive
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export default function DatasetDetails() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { getHeaders, api_url, user } = useAuth();

  const [dataset, setDataset] = useState(null);
  const [columns, setColumns] = useState([]);
  const [qualityReport, setQualityReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [exportingType, setExportingType] = useState(null);
  const [exportMessage, setExportMessage] = useState('');

  const fetchDetails = async () => {
    try {
      const [dsRes, colsRes, qualRes] = await Promise.all([
        fetch(`${api_url}/api/datasets/${id}`, { headers: getHeaders() }),
        fetch(`${api_url}/api/datasets/${id}/columns`, { headers: getHeaders() }),
        fetch(`${api_url}/api/datasets/${id}/quality`, { headers: getHeaders() })
      ]);

      if (dsRes.ok) setDataset(await dsRes.json());
      if (colsRes.ok) setColumns(await colsRes.json());
      if (qualRes.ok) setQualityReport(await qualRes.json());
    } catch (err) {
      console.error("Failed to load dataset details:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDetails();
  }, [id]);

  const handleDelete = async () => {
    if (!window.confirm("Are you sure you want to permanently delete this dataset? This will drop database tables and wipe raw files.")) return;

    try {
      const res = await fetch(`${api_url}/api/datasets/${id}`, {
        method: 'DELETE',
        headers: getHeaders()
      });
      if (res.ok) {
        alert("Dataset deleted successfully.");
        navigate('/datasets');
      } else {
        const err = await res.json();
        alert(`Deletion failed: ${err.detail || 'API error'}`);
      }
    } catch (err) {
      alert("Failed to connect to backend server.");
    }
  };

  const handleExport = async (type) => {
    setExportingType(type);
    setExportMessage('Queueing export compilation job in backend...');

    try {
      const endpoint = `${api_url}/api/exports/${type.toLowerCase()}`;
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getHeaders()
        },
        body: JSON.stringify({ dataset_id: parseInt(id) })
      });

      if (res.ok) {
        setExportMessage('Export compiling! Check download links on the Exports Manager page.');
        setTimeout(() => {
          navigate('/exports');
        }, 2500);
      } else {
        const err = await res.json();
        alert(`Export failed: ${err.detail}`);
        setExportingType(null);
      }
    } catch (err) {
      alert(`Network error during export request: ${err.message}`);
      setExportingType(null);
    }
  };

  if (loading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '50vh' }}>
        <div className="spinner" />
      </div>
    );
  }

  if (!dataset) {
    return (
      <div className="glass-card" style={{ padding: 40, textAlign: 'center' }}>
        <h4 style={{ color: 'var(--danger)' }}>Dataset Not Found</h4>
        <p style={{ marginTop: 8, color: 'var(--text-secondary)' }}>It might have been deleted or you do not have permission to view it.</p>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      {/* Top Banner Overview */}
      <div className="glass-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 20 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: '70%' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <h2 className="page-title">{dataset.name}</h2>
            <span style={{
              fontSize: 10,
              fontWeight: 700,
              padding: '3px 8px',
              borderRadius: 4,
              background: 'rgba(255,255,255,0.05)',
              color: 'var(--text-secondary)'
            }}>{dataset.license}</span>
          </div>
          <p style={{ color: 'var(--text-secondary)', fontSize: 13, lineHeight: 1.4 }}>
            {dataset.description || 'No description provided.'}
          </p>
        </div>

        {/* Action buttons */}
        <div style={{ display: 'flex', gap: 12 }}>
          <button
            className="btn btn-primary"
            onClick={() => navigate(`/datasets/${id}/dashboard`)}
            style={{ gap: 8 }}
          >
            <Play size={16} />
            <span>Launch Dashboard</span>
          </button>

          {(dataset.owner_id === user?.id || user?.role === 'ADMIN') && (
            <button className="btn btn-secondary" onClick={handleDelete} style={{ color: 'var(--danger)', borderColor: 'rgba(255, 23, 68, 0.15)' }}>
              <Trash2 size={16} />
            </button>
          )}
        </div>
      </div>

      {exportMessage && (
        <div style={{
          background: 'rgba(0, 176, 255, 0.08)',
          border: '1px solid var(--info)',
          color: 'var(--info)',
          padding: 12,
          borderRadius: 'var(--radius-md)',
          fontWeight: 500
        }}>
          {exportMessage}
        </div>
      )}

      {/* Grid: Quality score & Export settings */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
        gap: 24
      }}>
        {/* Cleaning report card */}
        <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <h3 style={{ fontSize: 16, fontWeight: 700 }}>Data Sanitization Report</h3>

          {qualityReport ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <StatRow label="Original Records Ingested" value={qualityReport.original_rows} />
              <StatRow label="Duplicate Records Wiped" value={qualityReport.duplicate_rows} />
              <StatRow label="Standardized Missing Fields" value={qualityReport.missing_values} />
              <StatRow label="Final Records Loaded" value={qualityReport.final_rows} />

              <div style={{
                marginTop: 8,
                paddingTop: 12,
                borderTop: '1px solid var(--border-color)',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center'
              }}>
                <span style={{ fontWeight: 600, color: 'var(--text-secondary)' }}>Calculated Data Quality Score</span>
                <span style={{
                  fontSize: 16,
                  fontWeight: 800,
                  color: dataset.data_quality_score >= 80 ? 'var(--success)' : '#ffd60a',
                  background: dataset.data_quality_score >= 80 ? 'rgba(0,230,118,0.1)' : 'rgba(255,214,10,0.1)',
                  padding: '4px 12px',
                  borderRadius: 'var(--radius-sm)'
                }}>{dataset.data_quality_score}/100</span>
              </div>
            </div>
          ) : (
            <div style={{ color: 'var(--text-muted)', fontSize: 13 }}>Cleaning report data not loaded.</div>
          )}
        </div>

        {/* Exports controller card */}
        <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <h3 style={{ fontSize: 16, fontWeight: 700 }}>Generate Analytical Exports</h3>
          <p style={{ color: 'var(--text-secondary)', fontSize: 12, lineHeight: 1.4 }}>
            Compile database outputs, metadata descriptions, and summary reports into standard files.
          </p>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 8 }}>
            <button
              disabled={exportingType !== null}
              onClick={() => handleExport('PDF')}
              className="btn btn-secondary"
              style={{ justifyContent: 'flex-start', gap: 12 }}
            >
              <FileText size={18} style={{ color: '#ff4d6d' }} />
              <div style={{ textAlign: 'left' }}>
                <div style={{ fontSize: 13, fontWeight: 600 }}>Summary PDF Report</div>
                <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>Metadata summary table & insights</div>
              </div>
            </button>

            <button
              disabled={exportingType !== null}
              onClick={() => handleExport('EXCEL')}
              className="btn btn-secondary"
              style={{ justifyContent: 'flex-start', gap: 12 }}
            >
              <FileSpreadsheet size={18} style={{ color: 'var(--success)' }} />
              <div style={{ textAlign: 'left' }}>
                <div style={{ fontSize: 13, fontWeight: 600 }}>Excel Data Workbook</div>
                <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>Clean records, stats, & metadata sheets</div>
              </div>
            </button>

            <button
              disabled={exportingType !== null}
              onClick={() => handleExport('ZIP')}
              className="btn btn-secondary"
              style={{ justifyContent: 'flex-start', gap: 12 }}
            >
              <FolderArchive size={18} style={{ color: 'var(--info)' }} />
              <div style={{ textAlign: 'left' }}>
                <div style={{ fontSize: 13, fontWeight: 600 }}>Full Report ZIP Package</div>
                <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>Bundled Excel, PDF, & metadata details</div>
              </div>
            </button>
          </div>
        </div>
      </div>

      {/* Columns List Table */}
      <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <div>
          <h3 style={{ fontSize: 16, fontWeight: 700 }}>Data Schema Attributes</h3>
          <p style={{ color: 'var(--text-secondary)', fontSize: 12, marginTop: 4 }}>
            System detected columns, metadata mapping, and key range constraints.
          </p>
        </div>

        <div className="data-table-container">
          <table className="data-table">
            <thead>
              <tr>
                <th>Column Name</th>
                <th>Original Name</th>
                <th>Data Type</th>
                <th>Null Count</th>
                <th>Unique Count</th>
                <th>Range Min / Max</th>
              </tr>
            </thead>
            <tbody>
              {columns.map(col => (
                <tr key={col.id}>
                  <td style={{ fontWeight: 600, color: 'var(--text-primary)' }}>{col.column_name}</td>
                  <td style={{ color: 'var(--text-secondary)' }}>{col.original_column_name}</td>
                  <td>
                    <span style={{
                      fontSize: 10,
                      fontWeight: 700,
                      padding: '2px 8px',
                      borderRadius: 4,
                      background: 'rgba(255,255,255,0.03)',
                      color: col.data_type === 'NUMERIC' ? 'var(--secondary)' :
                             col.data_type === 'DATETIME' ? 'var(--info)' : 'var(--text-primary)'
                    }}>{col.data_type}</span>
                  </td>
                  <td style={{ color: col.missing_count > 0 ? 'var(--warning)' : 'var(--text-muted)' }}>
                    {col.missing_count.toLocaleString()}
                  </td>
                  <td>{col.unique_count.toLocaleString()}</td>
                  <td style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                    {col.min_value !== null ? `${col.min_value} to ${col.max_value}` : 'N/A'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function StatRow({ label, value }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
      <span style={{ color: 'var(--text-secondary)' }}>{label}</span>
      <strong style={{ color: 'var(--text-primary)' }}>{value.toLocaleString()}</strong>
    </div>
  );
}
