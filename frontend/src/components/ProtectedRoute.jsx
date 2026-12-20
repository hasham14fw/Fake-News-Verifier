"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "../hooks/useAuth";
import Loader from "./Loader";
import Card from "./Card";

export default function ProtectedRoute({ children, requireAdmin = false }) {
  const router = useRouter();
  const { isAuthenticated, isAdmin, loading } = useAuth();

  useEffect(() => {
    if (!loading && !isAuthenticated) {
      router.replace("/login");
    }
  }, [loading, isAuthenticated, router]);

  if (loading) {
    return <Loader message="Checking authentication session..." />;
  }

  if (!isAuthenticated) {
    return <Loader message="Redirecting to login..." />;
  }

  if (requireAdmin && !isAdmin) {
    return (
      <Card title="Access Restricted">
        <p className="text-muted">
          This area requires administrator privileges. Sign in with an admin account to continue.
        </p>
      </Card>
    );
  }

  return children;
}
