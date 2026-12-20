"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { LogIn } from "lucide-react";
import Card from "../../components/Card";
import FormInput from "../../components/FormInput";
import { useAuth } from "../../hooks/useAuth";

export default function LoginPage() {
  const router = useRouter();
  const { login, isAuthenticated } = useAuth();

  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [serverError, setServerError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (isAuthenticated) {
      router.replace("/dashboard");
    }
  }, [isAuthenticated, router]);

  const validate = () => {
    const errors = {};
    if (!identifier.trim()) {
      errors.identifier = "Username or email is required.";
    }
    if (!password) {
      errors.password = "Password is required.";
    } else if (password.length < 8) {
      errors.password = "Password must be at least 8 characters.";
    }
    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setServerError("");
    if (!validate()) return;

    setSubmitting(true);
    try {
      await login(identifier.trim(), password);
      router.push("/dashboard");
    } catch (err) {
      setServerError(err.message || "Invalid credentials.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div style={{ maxWidth: "460px", margin: "2rem auto" }}>
      <Card
        title="Sign In"
        subtitle="Authenticate via OAuth2 to access the AI Workspace and Metrics."
        icon={<LogIn size={20} className="icon-glow" />}
      >
        {serverError && <div className="alert alert-error">{serverError}</div>}

        <form onSubmit={handleSubmit} noValidate>
          <FormInput
            label="Username or Email"
            name="identifier"
            value={identifier}
            onChange={(e) => setIdentifier(e.target.value)}
            placeholder="e.g. analyst_01 or user@example.com"
            error={fieldErrors.identifier}
            required
          />

          <FormInput
            label="Password"
            name="password"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Minimum 8 characters"
            error={fieldErrors.password}
            required
          />

          <button type="submit" className="btn-primary" style={{ width: "100%" }} disabled={submitting}>
            {submitting ? "Signing in..." : "Sign In"}
          </button>
        </form>

        <p className="text-muted" style={{ marginTop: "1rem", fontSize: "0.9rem", textAlign: "center" }}>
          Need an account?{" "}
          <Link href="/register" style={{ color: "var(--brand-light)", fontWeight: 600 }}>
            Register here
          </Link>
        </p>
      </Card>
    </div>
  );
}
