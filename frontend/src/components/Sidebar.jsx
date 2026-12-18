import React from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import {
  Database,
  UploadCloud,
  FileText,
  Settings,
  LogOut,
  User,
  Layers,
  Sparkles,
  HelpCircle,
  Home,
  Key,
  Bot
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export default function Sidebar() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  return (
    <aside style={{
      width: 'var(--sidebar-width)',
      height: '100vh',
      position: 'fixed',
      top: 0,
      left: 0,
      background: 'var(--bg-sidebar)',
      borderRight: '1px solid var(--border-color)',
      padding: '24px 16px',
      display: 'flex',
      flexDirection: 'column',
      justifyContent: 'space-between',
      zIndex: 100
    }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 32 }}>
        {/* Brand Header */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, paddingLeft: 8 }}>
          <div style={{
            background: 'linear-gradient(135deg, var(--primary) 0%, var(--accent-purple) 100%)',
            padding: 8,
            borderRadius: 'var(--radius-sm)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color: 'white'
          }}>
            <Layers size={20} />
          </div>
          <div>
            <h1 style={{ fontSize: 16, fontWeight: 800, letterSpacing: '0.5px' }}>
              OpenData<span style={{ color: 'var(--primary)' }}>Hub</span>
            </h1>
            <p style={{ fontSize: 10, color: 'var(--text-muted)', fontWeight: 500 }}>AI Analytics Platform</p>
          </div>
        </div>

        {/* Navigation Menu */}
        <nav style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <SidebarLink to="/" icon={<Home size={18} />} label="Overview" />
          <SidebarLink to="/datasets" icon={<Database size={18} />} label="Data Explorer" />
          {user && <SidebarLink to="/ai" icon={<Bot size={18} />} label="AI Assistant" />}
          {user && <SidebarLink to="/my-datasets" icon={<Sparkles size={18} />} label="My Workspaces" />}
          {user && <SidebarLink to="/exports" icon={<FileText size={18} />} label="Exports Manager" />}
          {user && user.role === 'ADMIN' && (
            <SidebarLink to="/admin" icon={<Settings size={18} />} label="Admin Dashboard" />
          )}
          {user && <SidebarLink to="/settings" icon={<Key size={18} />} label="API Connections" />}
        </nav>
      </div>

      {/* User Session Footer */}
      {user ? (
        <div style={{
          borderTop: '1px solid var(--border-color)',
          paddingTop: 16,
          display: 'flex',
          flexDirection: 'column',
          gap: 12
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, paddingLeft: 8 }}>
            <div style={{
              background: 'rgba(255, 255, 255, 0.05)',
              padding: 8,
              borderRadius: '50%',
              border: '1px solid var(--border-color)',
              color: 'var(--secondary)'
            }}>
              <User size={16} />
            </div>
            <div style={{ overflow: 'hidden' }}>
              <p style={{ fontWeight: 600, fontSize: 13, textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{user.name}</p>
              <p style={{ fontSize: 10, color: 'var(--text-muted)' }}>{user.role}</p>
            </div>
          </div>
          <button
            onClick={handleLogout}
            className="btn btn-secondary"
            style={{ width: '100%', justifyContent: 'flex-start', padding: '8px 12px' }}
          >
            <LogOut size={16} />
            <span>Sign Out</span>
          </button>
        </div>
      ) : (
        <button
          onClick={() => navigate('/login')}
          className="btn btn-primary"
          style={{ width: '100%' }}
        >
          <span>Sign In</span>
        </button>
      )}
    </aside>
  );
}

function SidebarLink({ to, icon, label }) {
  return (
    <NavLink
      to={to}
      style={({ isActive }) => ({
        display: 'flex',
        alignItems: 'center',
        gap: 12,
        padding: '10px 14px',
        borderRadius: 'var(--radius-md)',
        color: isActive ? 'var(--text-primary)' : 'var(--text-secondary)',
        background: isActive ? 'rgba(124, 77, 255, 0.15)' : 'transparent',
        border: isActive ? '1px solid rgba(124, 77, 255, 0.2)' : '1px solid transparent',
        textDecoration: 'none',
        fontWeight: isActive ? 600 : 500,
        fontSize: 13,
        transition: 'var(--transition-smooth)'
      })}
    >
      {icon}
      <span>{label}</span>
    </NavLink>
  );
}
