"use client";

import { useCallback, useState } from "react";
import { useAuth } from "./useAuth";

const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "");

/**
 * Custom hook wrapping fetch with Bearer JWT injection, standardized error parsing,
 * and automatic logout on 401 Unauthorized responses.
 */
export function useApi() {
  const { token, logout } = useAuth();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const request = useCallback(
    async (path, options = {}) => {
      setLoading(true);
      setError(null);

      try {
        const headers = {
          ...(options.body ? { "Content-Type": "application/json" } : {}),
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
          ...options.headers,
        };

        const res = await fetch(`${API_URL}${path}`, {
          ...options,
          headers,
        });

        const data = await res.json().catch(() => ({}));

        if (res.status === 401) {
          logout();
          throw new Error(data.detail || "Your session expired. Please sign in again.");
        }

        if (!res.ok) {
          const msg = data.errors?.[0]?.message || data.detail || `Request failed (${res.status})`;
          throw new Error(msg);
        }

        return data;
      } catch (err) {
        const message = err.message || "Network error while contacting API.";
        setError(message);
        throw err;
      } finally {
        setLoading(false);
      }
    },
    [token, logout]
  );

  return { request, loading, error, clearError: () => setError(null) };
}
