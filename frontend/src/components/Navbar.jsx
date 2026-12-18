import React from 'react';
import { Search, Bell, ShieldAlert } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export default function Navbar() {
  const { user } = useAuth();

  return (
    <header style={{
      display: 'flex',
      justifyContent: 'space-between',
      alignItems: 'center',
      borderBottom: '1px solid var(--border-color)',
      paddingBottom: 16,
      marginBottom: 8
    }}>
      {/* Search Bar */}
      <div style={{ position: 'relative', width: 300 }}>
        <Search size={16} style={{
          position: 'absolute',
          top: '50%',
          left: 12,
          transform: 'translateY(-50%)',
          color: 'var(--text-muted)'
        }} />
        <input
          type="text"
          placeholder="Search datasets, reports..."
          className="input-field"
          style={{
            width: '100%',
            paddingLeft: 36,
            paddingTop: 8,
            paddingBottom: 8,
            fontSize: 13,
            background: 'rgba(255, 255, 255, 0.02)'
          }}
        />
      </div>

      {/* Profile & Notifications */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
        <div style={{
          position: 'relative',
          padding: 8,
          borderRadius: 'var(--radius-sm)',
          background: 'rgba(255, 255, 255, 0.03)',
          border: '1px solid var(--border-color)',
          cursor: 'pointer',
          color: 'var(--text-secondary)'
        }}>
          <Bell size={16} />
          <span style={{
            position: 'absolute',
            top: 2,
            right: 2,
            width: 8,
            height: 8,
            background: 'var(--primary)',
            borderRadius: '50%'
          }} />
        </div>

        {user && user.role === 'ADMIN' && (
          <div style={{
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            background: 'rgba(255, 23, 68, 0.1)',
            border: '1px solid rgba(255, 17, 68, 0.2)',
            padding: '6px 12px',
            borderRadius: 'var(--radius-md)',
            color: 'var(--danger)',
            fontSize: 12,
            fontWeight: 600
          }}>
            <ShieldAlert size={14} />
            <span>Admin Console</span>
          </div>
        )}
      </div>
    </header>
  );
}
