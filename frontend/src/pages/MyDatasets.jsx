import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Database, Eye, Trash2, Calendar, FileSpreadsheet, Lock } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export default function MyDatasets() {
  const { getHeaders, api_url, user } = useAuth();
  const navigate = useNavigate();
  const [myDatasets, setMyDatasets] = useState([]);
  const [loading, setLoading] = useState(true);

  const fetchMyDatasets = async () => {
    try {
      const res = await fetch(`${api_url}/api/datasets`, {
        headers: getHeaders()
      });
      if (res.ok) {
        const data = await res.json();
        // Filter datasets owned by the logged-in user
        const owned = data.filter(d => d.owner_id === user?.id);
        setMyDatasets(owned);
      }
    } catch (err) {
      console.error("Failed to load my datasets:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchMyDatasets();
  }, [user]);

  const handleDelete = async (datasetId, datasetName) => {
    if (!window.confirm(`Are you sure you want to permanently delete '${datasetName}'? This action is irreversible.`)) return;

    try {
      const res = await fetch(`${api_url}/api/datasets/${datasetId}`, {
        method: 'DELETE',
        headers: getHeaders()
      });
      if (res.ok) {
        setMyDatasets(prev => prev.filter(d => d.id !== datasetId));
      } else {
        const err = await res.json();
        alert(`Deletion failed: ${err.detail || 'API error'}`);
      }
    } catch (err) {
      alert("Failed to delete dataset.");
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      <div className="page-header">
        <div>
          <h2 className="page-title">My Workspaces</h2>
          <p className="page-subtitle">Manage visibility and access permissions for your uploaded datasets.</p>
        </div>
        <button className="btn btn-primary" onClick={() => navigate('/upload')}>
          <span>Ingest New Dataset</span>
        </button>
      </div>

      {loading ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: '45px 0' }}>
          <div className="spinner" />
        </div>
      ) : myDatasets.length === 0 ? (
        <div className="glass-card" style={{
          padding: '60px 20px',
          textAlign: 'center',
          color: 'var(--text-secondary)'
        }}>
          <Database size={40} style={{ color: 'var(--text-muted)', marginBottom: 12 }} />
          <h4 style={{ fontWeight: 600, fontSize: 16 }}>No workspaces found</h4>
          <p style={{ fontSize: 13, marginTop: 4 }}>You haven't uploaded any private datasets yet.</p>
        </div>
      ) : (
        <div style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))',
          gap: 20
        }}>
          {myDatasets.map(dataset => (
            <div key={dataset.id} className="glass-card" style={{
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
              gap: 16,
              background: 'rgba(255,255,255,0.015)'
            }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--text-muted)' }}>
                    <Lock size={12} />
                    <span style={{ fontSize: 11, fontWeight: 500 }}>{dataset.visibility}</span>
                  </div>
                  <span style={{
                    fontSize: 10,
                    fontWeight: 700,
                    color: dataset.status === 'SUCCESS' ? 'var(--success)' : 'var(--warning)',
                    textTransform: 'uppercase'
                  }}>{dataset.status}</span>
                </div>

                <div>
                  <h3 style={{ fontSize: 16, fontWeight: 700 }}>{dataset.name}</h3>
                  <p style={{
                    color: 'var(--text-secondary)',
                    fontSize: 12,
                    lineHeight: 1.4,
                    marginTop: 6,
                    display: '-webkit-box',
                    WebkitLineClamp: 2,
                    WebkitBoxOrient: 'vertical',
                    overflow: 'hidden'
                  }}>{dataset.description || 'No description provided.'}</p>
                </div>
              </div>

              <div style={{
                borderTop: '1px solid var(--border-color)',
                paddingTop: 12,
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center'
              }}>
                <div style={{ display: 'flex', gap: 10, fontSize: 11, color: 'var(--text-secondary)' }}>
                  <span>Rows: <strong>{dataset.row_count.toLocaleString()}</strong></span>
                  <span>Cols: <strong>{dataset.column_count}</strong></span>
                </div>

                <div style={{ display: 'flex', gap: 8 }}>
                  <button
                    onClick={() => navigate(`/datasets/${dataset.id}`)}
                    className="btn btn-secondary"
                    style={{ padding: 6 }}
                  >
                    <Eye size={14} />
                  </button>
                  <button
                    onClick={() => handleDelete(dataset.id, dataset.name)}
                    className="btn btn-secondary"
                    style={{ padding: 6, color: 'var(--danger)', borderColor: 'rgba(255,23,68,0.1)' }}
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
