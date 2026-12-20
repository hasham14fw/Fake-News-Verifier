"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ShieldAlert, Trash2, Users } from "lucide-react";
import Card from "../../components/Card";
import Loader from "../../components/Loader";
import ProtectedRoute from "../../components/ProtectedRoute";
import StatusBadge from "../../components/StatusBadge";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";

export default function AdminPage() {
  const { request } = useApi();
  const { user: currentUser } = useAuth();

  const [users, setUsers] = useState([]);
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [actionMsg, setActionMsg] = useState("");
  const [error, setError] = useState("");
  const [busyAction, setBusyAction] = useState(false);

  const loadAdminData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [usersRes, logsRes] = await Promise.all([
        request("/admin/users"),
        request("/admin/logs?limit=25"),
      ]);
      setUsers(usersRes.items || []);
      setLogs(logsRes.items || []);
    } catch (err) {
      setError(err.message || "Failed to load admin console data.");
    } finally {
      setLoading(false);
    }
  }, [request]);

  useEffect(() => {
    loadAdminData();
  }, [loadAdminData]);

  const handleToggleRole = async (targetUser) => {
    const nextRole = targetUser.role === "admin" ? "user" : "admin";
    setActionMsg("");
    setError("");
    try {
      await request(`/admin/users/${targetUser.id}/role`, {
        method: "PUT",
        body: JSON.stringify({ role: nextRole }),
      });
      setUsers((prev) =>
        prev.map((u) => (u.id === targetUser.id ? { ...u, role: nextRole } : u))
      );
      setActionMsg(`Updated ${targetUser.username} role to ${nextRole}.`);
    } catch (err) {
      setError(err.message);
    }
  };

  const handleDeleteUser = async (targetUser) => {
    setActionMsg("");
    setError("");
    try {
      await request(`/admin/users/${targetUser.id}`, { method: "DELETE" });
      setUsers((prev) => prev.filter((u) => u.id !== targetUser.id));
      setActionMsg(`Deleted user ${targetUser.username}.`);
    } catch (err) {
      setError(err.message);
    }
  };

  const handleReloadModels = async () => {
    setBusyAction(true);
    setActionMsg("");
    setError("");
    try {
      const res = await request("/admin/reload", { method: "POST" });
      setActionMsg(res.detail || "Models reloaded.");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyAction(false);
    }
  };

  const handleRetrain = async () => {
    setBusyAction(true);
    setActionMsg("");
    setError("");
    try {
      const res = await request("/admin/retrain", { method: "POST" });
      setActionMsg(`${res.detail} Best model: ${res.best_model}`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyAction(false);
    }
  };

  return (
    <ProtectedRoute requireAdmin>
      <div style={{ display: "flex", flexDirection: "column", gap: "1.5rem" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1rem" }}>
          <div>
            <h1 style={{ fontSize: "2.1rem" }}>
              Admin <span className="text-gradient">Control Panel</span>
            </h1>
          </div>

          <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap" }}>
            <button type="button" className="btn-secondary" disabled={busyAction} onClick={handleReloadModels}>
              <RefreshCw size={16} /> Reload Models
            </button>
            <button type="button" className="btn-primary" disabled={busyAction} onClick={handleRetrain}>
              <ShieldAlert size={16} /> Retrain 5-Stage Pipeline
            </button>
          </div>
        </div>

        {actionMsg && <div className="alert alert-success">{actionMsg}</div>}
        {error && <div className="alert alert-error">{error}</div>}

        {loading ? (
          <Loader message="Loading users and audit logs..." />
        ) : (
          <>
            <Card title={`Registered Users (${users.length})`} icon={<Users size={20} className="icon-glow" />}>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Username</th>
                      <th>Email</th>
                      <th>Role</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {users.map((u) => (
                      <tr key={u.id}>
                        <td>{u.username}</td>
                        <td className="text-muted">{u.email}</td>
                        <td>
                          <span className={`badge ${u.role === "admin" ? "badge-true" : "badge-info"}`}>
                            {u.role}
                          </span>
                        </td>
                        <td>
                          <div style={{ display: "flex", gap: "0.5rem" }}>
                            <button
                              type="button"
                              className="btn-secondary"
                              style={{ padding: "0.35rem 0.75rem", fontSize: "0.8rem" }}
                              disabled={u.id === currentUser?.id}
                              onClick={() => handleToggleRole(u)}
                            >
                              Switch Role
                            </button>
                            <button
                              type="button"
                              className="btn-danger"
                              style={{ padding: "0.35rem 0.75rem", fontSize: "0.8rem" }}
                              disabled={u.id === currentUser?.id}
                              onClick={() => handleDeleteUser(u)}
                            >
                              <Trash2 size={13} /> Delete
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>

            <Card title={`System Prediction Audit Logs (${logs.length})`}>
              {logs.length === 0 ? (
                <p className="text-muted">No predictions logged across the system yet.</p>
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>User</th>
                        <th>Title</th>
                        <th>Verdict</th>
                        <th>Confidence</th>
                      </tr>
                    </thead>
                    <tbody>
                      {logs.map((log) => (
                        <tr key={log.id}>
                          <td>{log.username}</td>
                          <td>{log.title}</td>
                          <td><StatusBadge label={log.prediction} /></td>
                          <td>{(log.confidence * 100).toFixed(1)}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </>
        )}
      </div>
    </ProtectedRoute>
  );
}
