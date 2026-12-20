import "./globals.css";
import { AuthProvider } from "../hooks/useAuth";
import Navbar from "../components/Navbar";
import Footer from "../components/Footer";

export const metadata = {
  title: "SmartVerifier — AI Fake News Verification Platform",
  description:
    "Full-stack AI fake news detection powered by a 5-stage scikit-learn pipeline, FastAPI, MongoDB, and Next.js.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>
        <AuthProvider>
          <div className="app-shell">
            <Navbar />
            <main className="main-content">{children}</main>
            <Footer />
          </div>
        </AuthProvider>
      </body>
    </html>
  );
}
