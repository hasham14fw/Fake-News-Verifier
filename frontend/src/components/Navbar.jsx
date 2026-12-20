"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { LogOut, Menu, ShieldCheck, X } from "lucide-react";
import { useAuth } from "../hooks/useAuth";

export default function Navbar() {
  const pathname = usePathname();
  const router = useRouter();
  const { isAuthenticated, isAdmin, user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);

  const navItems = [
    { href: "/", label: "Home" },
    { href: "/docs", label: "Model Docs" },
    { href: "/leaderboard", label: "Leaderboard" },
    ...(isAuthenticated
      ? [
          { href: "/dashboard", label: "Workspace" },
          { href: "/metrics", label: "Metrics" },
          ...(isAdmin ? [{ href: "/admin", label: "Admin" }] : []),
        ]
      : [
          { href: "/login", label: "Login" },
          { href: "/register", label: "Register" },
        ]),
  ];

  const handleLogout = () => {
    logout();
    setMenuOpen(false);
    router.push("/login");
  };

  return (
    <>
      <nav className="navbar glass">
        <Link href="/" className="logo-link" onClick={() => setMenuOpen(false)}>
          <ShieldCheck size={26} className="icon-glow" />
          <span className="text-gradient">SmartVerifier</span>
        </Link>

        {/* Desktop navigation */}
        <div className="nav-links desktop-nav">
          {navItems.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={`nav-item ${pathname === item.href ? "active" : ""}`}
            >
              {item.label}
            </Link>
          ))}

          {isAuthenticated && (
            <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
              <span className="badge badge-info">
                {user?.username}
              </span>
              <button
                type="button"
                className="btn-secondary"
                style={{ padding: "0.45rem 0.9rem", fontSize: "0.85rem" }}
                onClick={handleLogout}
              >
                <LogOut size={15} /> Logout
              </button>
            </div>
          )}
        </div>

        {/* Mobile menu button */}
        <button
          type="button"
          className="mobile-toggle"
          aria-label="Toggle navigation menu"
          onClick={() => setMenuOpen((prev) => !prev)}
        >
          {menuOpen ? <X size={26} className="icon-glow" /> : <Menu size={26} className="icon-glow" />}
        </button>
      </nav>

      {/* Mobile slide-over drawer */}
      {menuOpen && (
        <div className="mobile-drawer">
          {navItems.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={`nav-item ${pathname === item.href ? "active" : ""}`}
              style={{ padding: "0.65rem 0" }}
              onClick={() => setMenuOpen(false)}
            >
              {item.label}
            </Link>
          ))}

          {isAuthenticated && (
            <button
              type="button"
              className="btn-danger"
              style={{ marginTop: "0.75rem" }}
              onClick={handleLogout}
            >
              <LogOut size={16} /> Logout ({user?.username})
            </button>
          )}
        </div>
      )}
    </>
  );
}
