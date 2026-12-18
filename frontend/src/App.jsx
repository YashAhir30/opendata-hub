import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import Layout from './layouts/Layout';

// Pages
import Home from './pages/Home';
import Login from './pages/Login';
import Register from './pages/Register';
import DatasetExplorer from './pages/DatasetExplorer';
import DatasetDetails from './pages/DatasetDetails';
import Dashboard from './pages/Dashboard';
import UploadDataset from './pages/UploadDataset';
import AiAssistant from './pages/AiAssistant';
import MyDatasets from './pages/MyDatasets';
import Exports from './pages/Exports';
import AdminDashboard from './pages/AdminDashboard';
import Settings from './pages/Settings';

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          {/* Public Auth routes */}
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />

          {/* Protected Main Workspace layout routes */}
          <Route path="/" element={<Layout />}>
            <Route index element={<Home />} />
            <Route path="datasets" element={<DatasetExplorer />} />
            <Route path="datasets/:id" element={<DatasetDetails />} />
            <Route path="datasets/:id/dashboard" element={<Dashboard />} />
            <Route path="upload" element={<Navigate to="/ai" replace />} />
            <Route path="ai" element={<AiAssistant />} />
            <Route path="my-datasets" element={<MyDatasets />} />
            <Route path="exports" element={<Exports />} />
            <Route path="admin" element={<AdminDashboard />} />
            <Route path="settings" element={<Settings />} />
          </Route>
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
