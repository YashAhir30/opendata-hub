import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Search, Database, Calendar, EyeOff, BarChart2, Sparkles, Filter, HelpCircle } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export default function DatasetExplorer() {
  const { getHeaders, api_url } = useAuth();
  const navigate = useNavigate();
  const [datasets, setDatasets] = useState([]);
  const [loading, setLoading] = useState(true);

  // Filtering states
  const [searchTerm, setSearchTerm] = useState('');
  const [sourceFilter, setSourceFilter] = useState('');
  const [visibilityFilter, setVisibilityFilter] = useState('');

  const fetchDatasets = async () => {
    setLoading(true);
    try {
      // Build query string params
      const params = new URLSearchParams();
      if (searchTerm) params.append('search', searchTerm);
      if (sourceFilter) params.append('source_type', sourceFilter);
      if (visibilityFilter) params.append('visibility', visibilityFilter);

      const res = await fetch(`${api_url}/api/datasets?${params.toString()}`, {
        headers: getHeaders()
      });
      if (res.ok) {
        setDatasets(await res.json());
      }
    } catch (err) {
      console.error("Failed to load datasets:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDatasets();
  }, [searchTerm, sourceFilter, visibilityFilter]);

  const getQualityColor = (score) => {
    if (score >= 80) return 'var(--success)';
    if (score >= 50) return '#ff9100'; // Orange
    return 'var(--danger)';
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      {/* Header */}
      <div className="page-header">
        <div>
          <h2 className="page-title">Dataset Explorer</h2>
          <p className="page-subtitle">Search, filter, and discover available public and uploaded datasets.</p>
        </div>
        <button className="btn btn-primary" onClick={() => navigate('/upload')}>
          <span>Ingest New Dataset</span>
        </button>
      </div>

      {/* Filter Toolbar */}
      <div className="glass-card" style={{
        padding: '16px 20px',
        display: 'flex',
        flexWrap: 'wrap',
        gap: 16,
        alignItems: 'center',
        background: 'rgba(255, 255, 255, 0.01)'
      }}>
        {/* Search */}
        <div style={{ position: 'relative', flexGrow: 1, minWidth: 200 }}>
          <Search size={16} style={{ position: 'absolute', top: 12, left: 12, color: 'var(--text-muted)' }} />
          <input
            type="text"
            placeholder="Search datasets by keyword..."
            value={searchTerm}
            onChange={e => setSearchTerm(e.target.value)}
            className="input-field"
            style={{ width: '100%', paddingLeft: 36, paddingTop: 8, paddingBottom: 8 }}
          />
        </div>

        {/* Source Type Filter */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Filter size={14} style={{ color: 'var(--text-secondary)' }} />
          <select
            value={sourceFilter}
            onChange={e => setSourceFilter(e.target.value)}
            className="input-field"
            style={{ paddingTop: 8, paddingBottom: 8, fontSize: 13, background: 'rgba(0,0,0,0.2)' }}
          >
            <option value="">All Sources</option>
            <option value="PUBLIC_SOURCE">Public Sources</option>
            <option value="USER_UPLOAD">User Uploads</option>
          </select>
        </div>

        {/* Visibility Filter */}
        <div>
          <select
            value={visibilityFilter}
            onChange={e => setVisibilityFilter(e.target.value)}
            className="input-field"
            style={{ paddingTop: 8, paddingBottom: 8, fontSize: 13, background: 'rgba(0,0,0,0.2)' }}
          >
            <option value="">All Visibility</option>
            <option value="PUBLIC">Public</option>
            <option value="PRIVATE">Private</option>
          </select>
        </div>
      </div>

      {/* Datasets Feeds Grid */}
      {loading ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: '40px 0' }}>
          <div className="spinner" />
        </div>
      ) : datasets.length === 0 ? (
        <div className="glass-card" style={{
          padding: '60px 20px',
          textAlign: 'center',
          color: 'var(--text-secondary)'
        }}>
          <Database size={40} style={{ color: 'var(--text-muted)', marginBottom: 12 }} />
          <h4 style={{ fontWeight: 600, fontSize: 16 }}>No datasets found</h4>
          <p style={{ fontSize: 13, marginTop: 4 }}>Try adjusting your search filters or upload a new file.</p>
        </div>
      ) : (
        <div style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))',
          gap: 24
        }}>
          {datasets.map(dataset => (
            <div
              key={dataset.id}
              className="glass-card"
              onClick={() => navigate(`/datasets/${dataset.id}`)}
              style={{
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                gap: 16,
                cursor: 'pointer',
                transition: 'var(--transition-smooth)'
              }}
            >
              <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                {/* Meta details */}
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                  <div style={{
                    fontSize: 9,
                    fontWeight: 700,
                    padding: '3px 8px',
                    borderRadius: 4,
                    background: dataset.source_type === 'PUBLIC_SOURCE' ? 'rgba(0, 229, 255, 0.1)' : 'rgba(124, 77, 255, 0.1)',
                    color: dataset.source_type === 'PUBLIC_SOURCE' ? 'var(--secondary)' : 'var(--primary)',
                    textTransform: 'uppercase',
                    letterSpacing: '0.5px'
                  }}>
                    {dataset.source_type.replace('_', ' ')}
                  </div>

                  {dataset.visibility === 'PRIVATE' && (
                    <div style={{ color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: 4 }}>
                      <EyeOff size={12} />
                      <span style={{ fontSize: 10 }}>Private</span>
                    </div>
                  )}
                </div>

                {/* Name & desc */}
                <div>
                  <h3 style={{ fontSize: 16, fontWeight: 700, lineHeight: 1.3 }}>{dataset.name}</h3>
                  <p style={{
                    color: 'var(--text-secondary)',
                    fontSize: 12,
                    lineHeight: 1.4,
                    marginTop: 6,
                    display: '-webkit-box',
                    WebkitLineClamp: 2,
                    WebkitBoxOrient: 'vertical',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis'
                  }}>
                    {dataset.description || 'No description provided.'}
                  </p>
                </div>
              </div>

              {/* Footer stats */}
              <div style={{
                borderTop: '1px solid var(--border-color)',
                paddingTop: 14,
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center'
              }}>
                <div style={{ display: 'flex', gap: 12, color: 'var(--text-muted)', fontSize: 11 }}>
                  <div>
                    Rows: <strong style={{ color: 'var(--text-primary)' }}>{dataset.row_count.toLocaleString()}</strong>
                  </div>
                  <div>
                    Cols: <strong style={{ color: 'var(--text-primary)' }}>{dataset.column_count}</strong>
                  </div>
                </div>

                {dataset.status === 'SUCCESS' ? (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <div style={{
                      width: 8,
                      height: 8,
                      borderRadius: '50%',
                      background: getQualityColor(dataset.data_quality_score)
                    }} />
                    <span style={{ fontSize: 11, fontWeight: 600, color: 'var(--text-secondary)' }}>
                      Quality: {dataset.data_quality_score}%
                    </span>
                  </div>
                ) : (
                  <span style={{
                    fontSize: 10,
                    fontWeight: 700,
                    color: dataset.status === 'FAILED' ? 'var(--danger)' : 'var(--warning)',
                    textTransform: 'uppercase'
                  }}>
                    {dataset.status}
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
