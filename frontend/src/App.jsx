import React, { useState, useRef } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { ShieldCheck, Upload, FileText, CheckCircle, AlertTriangle, XCircle, HelpCircle, Search, Loader, ArrowRight, Info, Mail, Menu, X } from 'lucide-react';
import './App.css';

function App() {
  const [activeTab, setActiveTab] = useState('home');
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const [imageFile, setImageFile] = useState(null);
  const [imagePreview, setImagePreview] = useState(null);
  const [extractedText, setExtractedText] = useState('');
  const [isExtracting, setIsExtracting] = useState(false);
  const [isVerifying, setIsVerifying] = useState(false);
  const [verificationResult, setVerificationResult] = useState(null);

  const fileInputRef = useRef(null);

  const handleFileChange = (e) => {
    const file = e.target.files[0];
    if (file) {
      setImageFile(file);
      setImagePreview(URL.createObjectURL(file));
      setExtractedText('');
      setVerificationResult(null);
    }
  };

  const handleDrop = (e) => {
    e.preventDefault();
    const file = e.dataTransfer.files[0];
    if (file && file.type.startsWith('image/')) {
      setImageFile(file);
      setImagePreview(URL.createObjectURL(file));
      setExtractedText('');
      setVerificationResult(null);
    }
  };

  const preventDefault = (e) => e.preventDefault();

  const handleExtractText = async () => {
    if (!imageFile) return alert("Please upload an image first.");
    
    setIsExtracting(true);
    const formData = new FormData();
    formData.append("image", imageFile);

    try {
      const res = await fetch(`${import.meta.env.VITE_API_URL || ''}/api/ocr`, {
        method: 'POST',
        body: formData
      });
      const data = await res.json();
      
      if (data.success) {
        setExtractedText(data.text);
      } else {
        alert("Failed to extract text: " + data.error);
      }
    } catch (err) {
      console.error(err);
      alert("Error processing image.");
    } finally {
      setIsExtracting(false);
    }
  };

  const handleVerify = async () => {
    if (!extractedText.trim()) return alert("Please provide text to verify.");
    
    setIsVerifying(true);
    setVerificationResult(null);
    
    try {
      const res = await fetch(`${import.meta.env.VITE_API_URL || ''}/api/verify_news`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: extractedText })
      });
      const data = await res.json();
      
      if (data.success) {
        setVerificationResult(data);
      } else {
        alert("Verification failed: " + data.error);
      }
    } catch (err) {
      console.error(err);
      alert("Error verifying text.");
    } finally {
      setIsVerifying(false);
    }
  };

  // Render content based on active tab
  const renderContent = () => {
    if (activeTab === 'home') {
      return (
        <motion.div 
          key="home"
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -20 }}
          className="hero"
        >
          <motion.div
            initial={{ scale: 0.8, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            transition={{ delay: 0.2 }}
            className="mb-4"
          >
            <ShieldCheck size={80} className="icon-glow" />
          </motion.div>
          
          <h1>
            Verify Before You <span className="text-gradient">Share</span>
          </h1>
          
          <p>
            Combat misinformation with our AI-powered Smart News Verifier. 
            Upload an image, extract claims, and verify facts instantly using advanced machine learning models.
          </p>
          
          <div className="hero-buttons">
            <button className="btn-primary" onClick={() => setActiveTab('verifier')}>
              Start Verifying <ArrowRight size={20} />
            </button>
            <button className="btn-secondary" onClick={() => setActiveTab('about')}>
              Learn More
            </button>
          </div>
        </motion.div>
      );
    }

    if (activeTab === 'verifier') {
      return (
        <motion.div 
          key="verifier"
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -20 }}
          className="verifier-section"
        >
          <h2 className="section-title">
            News <span className="text-gradient">Analysis</span>
          </h2>
          
          <div className="verifier-grid">
            {/* Left Column - Upload & OCR */}
            <div className="glass upload-card">
              <h3 className="flex-center gap-2 mb-4" style={{justifyContent: 'flex-start'}}>
                <Upload size={24} className="icon-glow" /> Upload Image
              </h3>
              
              {!imagePreview ? (
                <div 
                  className="drop-zone"
                  onClick={() => fileInputRef.current?.click()}
                  onDragOver={preventDefault}
                  onDrop={handleDrop}
                >
                  <Upload size={48} className="drop-icon mx-auto" style={{margin: '0 auto'}} />
                  <p>Click to browse or drag & drop an image here</p>
                  <input 
                    type="file" 
                    accept="image/*" 
                    className="hidden" 
                    style={{display: 'none'}}
                    ref={fileInputRef}
                    onChange={handleFileChange}
                  />
                </div>
              ) : (
                <div className="image-preview-container" style={{ position: 'relative' }}>
                   <img src={imagePreview} alt="Preview" className="image-preview" />
                   <button 
                     className="btn-secondary mt-4 w-full"
                     onClick={() => { setImageFile(null); setImagePreview(null); setExtractedText(''); }}
                   >
                     Clear Image
                   </button>
                </div>
              )}
              
              <button 
                className="btn-primary w-full flex-center gap-2 mt-4" 
                onClick={handleExtractText}
                disabled={!imageFile || isExtracting}
                style={{ opacity: (!imageFile || isExtracting) ? 0.7 : 1 }}
              >
                {isExtracting ? <div className="spinner" /> : <FileText size={20} />}
                {isExtracting ? 'Extracting Text...' : 'Generate Text from Image'}
              </button>
            </div>
            
            {/* Right Column - Verify & Results */}
            <div className="glass upload-card">
              <h3 className="flex-center gap-2 mb-4" style={{justifyContent: 'flex-start'}}>
                <Search size={24} className="icon-glow" /> Text Verification
              </h3>
              
              <textarea 
                className="text-area"
                placeholder="Generated text will appear here... Or type/paste text manually to verify."
                value={extractedText}
                onChange={(e) => setExtractedText(e.target.value)}
              />
              
              <button 
                className="btn-primary w-full flex-center gap-2 mt-4" 
                onClick={handleVerify}
                disabled={!extractedText || isVerifying}
                style={{ 
                  background: 'var(--success)', 
                  boxShadow: '0 0 20px rgba(16, 185, 129, 0.4)',
                  opacity: (!extractedText || isVerifying) ? 0.7 : 1 
                }}
              >
                {isVerifying ? <div className="spinner" /> : <ShieldCheck size={20} />}
                {isVerifying ? 'Verifying facts...' : 'Verify News'}
              </button>
            </div>
          </div>

          {/* Verification Results Display */}
          <AnimatePresence>
            {verificationResult && (
              <motion.div 
                initial={{ opacity: 0, height: 0, mt: 0 }}
                animate={{ opacity: 1, height: 'auto', mt: 40 }}
                exit={{ opacity: 0, height: 0 }}
                style={{ overflow: 'hidden' }}
              >
                <div className="glass results-card mt-4">
                  <h3 className="section-title" style={{ fontSize: '1.8rem', marginBottom: '1.5rem', marginTop: 0 }}>
                    Verification Report
                  </h3>
                  
                  {/* AI Models Results Grid */}
                  <h4 className="mb-4" style={{ color: 'var(--text-muted)' }}>1. Model Predictions</h4>
                  <div className="models-grid">
                    {Object.entries(verificationResult.results).map(([model, result]) => {
                      const isFake = result.toString().includes("Fake");
                      return (
                        <div key={model} className={`model-result ${isFake ? 'fake' : 'true'}`}>
                          <div className="model-result-title">{model}</div>
                          <div className="model-result-value">{result}</div>
                        </div>
                      );
                    })}
                  </div>

                  {/* Online Verification Results */}
                  {verificationResult.online_verification && (
                    <div className="report-card mt-4">
                      <div className="report-header">
                        <Search className="icon-glow" size={24} />
                        <span className="report-title">External Analysis</span>
                      </div>
                      
                      {typeof verificationResult.online_verification === 'object' && verificationResult.online_verification.truth_classification ? (
                        <>
                          {(() => {
                            const cls = verificationResult.online_verification.truth_classification || "UNKNOWN";
                            let statusClass = "unknown";
                            let Icon = HelpCircle;
                            
                            if (cls.includes("TRUE") && !cls.includes("PARTIALLY")) {
                              statusClass = "true";
                              Icon = CheckCircle;
                            } else if (cls.includes("PARTIALLY")) {
                              statusClass = "partial";
                              Icon = AlertTriangle;
                            } else if (cls.includes("FALSE") || cls.includes("MISLEADING")) {
                              statusClass = "fake";
                              Icon = XCircle;
                            }
                            
                            return (
                              <div className={`status-badge flex-center gap-2 ${statusClass}`}>
                                <Icon size={24} /> {cls} 
                                <span style={{fontSize: '0.8em', opacity: 0.8, marginLeft: '10px'}}>
                                  ({(verificationResult.online_verification.confidence_score * 100).toFixed(0)}% Confident)
                                </span>
                              </div>
                            );
                          })()}
                          
                          <div className="mb-4 mt-4 text-muted">
                            <strong style={{color: '#fff'}}>Analysis:</strong> {verificationResult.online_verification.reasoning}
                          </div>
                          
                          {verificationResult.online_verification.trusted_evidence?.length > 0 && (
                            <div>
                              <strong style={{color: 'var(--success)'}}>Verified Sources:</strong>
                              <div style={{marginTop: '0.5rem'}}>
                                {verificationResult.online_verification.trusted_evidence.map((ev, i) => (
                                  <a key={i} href={ev.url} target="_blank" rel="noreferrer" className="source-link">
                                    {ev.source}: {ev.title}
                                  </a>
                                ))}
                              </div>
                            </div>
                          )}
                        </>
                      ) : (
                        <p>{typeof verificationResult.online_verification === 'string' 
                            ? verificationResult.online_verification 
                            : verificationResult.online_verification.message || "Unknown external result"}</p>
                      )}
                    </div>
                  )}
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </motion.div>
      );
    }

    if (activeTab === 'about') {
      return (
        <motion.div 
          key="about"
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -20 }}
          className="verifier-section"
          style={{ maxWidth: '800px' }}
        >
          <div className="glass upload-card text-center" style={{ padding: '3rem' }}>
            <Info size={48} className="icon-glow mb-4 mx-auto" style={{ margin: '0 auto 1.5rem auto' }} />
            <h2 className="section-title mt-4">About the Project</h2>
            <p className="mb-4 text-muted" style={{ lineHeight: 1.8 }}>
              This Artificial Intelligence-powered News Verifier uses a robust tech stack including Machine Learning models (Logistic Regression, Decision Trees, Gradient Boosting, Random Forest) to identify misinformation and "Fake News" accurately. 
            </p>
            <p className="text-muted" style={{ lineHeight: 1.8 }}>
              Built as a comprehensive fact-checking platform by students from Air University Islamabad. Simply upload an image or insert text claims to initiate an end-to-end verification process!
            </p>
          </div>
        </motion.div>
      );
    }
  };

  return (
    <div className="app-container">
      {/* Dynamic Background Elements */}
      <div className="bg-orb orb-1"></div>
      <div className="bg-orb orb-2"></div>

      {/* Navigation */}
      <nav className="navbar glass" style={{borderRadius: 0, borderTop: 0, borderLeft: 0, borderRight: 0}}>
        <div className="logo-container">
          <ShieldCheck className="icon-glow" size={28} />
          <span>SmartVerifier</span>
        </div>
        
        {/* Desktop Nav */}
        <div className="nav-links desktop-nav">
          <div className={`nav-item ${activeTab === 'home' ? 'active' : ''}`} onClick={() => setActiveTab('home')}>Home</div>
          <div className={`nav-item ${activeTab === 'verifier' ? 'active' : ''}`} onClick={() => setActiveTab('verifier')}>Verifier</div>
          <div className={`nav-item ${activeTab === 'about' ? 'active' : ''}`} onClick={() => setActiveTab('about')}>About</div>
        </div>

        {/* Mobile Hamburger Icon */}
        <div className="mobile-toggle" onClick={() => setIsMobileMenuOpen(!isMobileMenuOpen)}>
          {isMobileMenuOpen ? <X size={28} className="icon-glow" /> : <Menu size={28} className="icon-glow" />}
        </div>
      </nav>

      {/* Mobile Menu Overlay */}
      <AnimatePresence>
        {isMobileMenuOpen && (
          <motion.div 
            initial={{ opacity: 0, x: "100%" }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: "100%" }}
            transition={{ type: "spring", bounce: 0, duration: 0.4 }}
            className="mobile-nav glass"
          >
            <div className={`mobile-nav-item ${activeTab === 'home' ? 'active' : ''}`} onClick={() => {setActiveTab('home'); setIsMobileMenuOpen(false);}}>Home</div>
            <div className={`mobile-nav-item ${activeTab === 'verifier' ? 'active' : ''}`} onClick={() => {setActiveTab('verifier'); setIsMobileMenuOpen(false);}}>Verifier</div>
            <div className={`mobile-nav-item ${activeTab === 'about' ? 'active' : ''}`} onClick={() => {setActiveTab('about'); setIsMobileMenuOpen(false);}}>About</div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Main Content Area */}
      <main style={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
        <AnimatePresence mode="wait">
          {renderContent()}
        </AnimatePresence>
      </main>

      {/* Footer */}
      <footer className="glass" style={{borderRadius: 0, borderBottom: 0, borderLeft: 0, borderRight: 0}}>
        <div style={{ display: 'flex', justifyContent: 'center', gap: '1.5rem', marginBottom: '1rem' }}>
          <a href="mailto:hasham14fw@gmail.com" style={{ color: 'var(--text-muted)' }}><Mail size={24} /></a>
        </div>
        <p>Developed in Air University Islamabad</p>
      </footer>
    </div>
  );
}

export default App;
