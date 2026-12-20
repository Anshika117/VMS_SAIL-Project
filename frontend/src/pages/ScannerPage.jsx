import React, { useEffect, useRef, useState } from "react";
import { api } from "../api";

export default function ScannerPage({ onScan }) {
  const [token, setToken] = useState("");
  const [eventType, setEventType] = useState("entry");
  const [gateName, setGateName] = useState("Main Gate");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [scanning, setScanning] = useState(false);
  const [cameraActive, setCameraActive] = useState(false);
  const videoRef = useRef(null);
  const streamRef = useRef(null);

  const stopCamera = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setCameraActive(false);
  };

  useEffect(() => () => stopCamera(), []);

  const submitScan = async (rawToken) => {
    const clean = (rawToken ?? token).trim();
    if (!clean) return;
    setError("");
    setResult(null);
    setScanning(true);
    try {
      const res = await api("/scans", {
        method: "POST",
        body: { token: clean, event_type: eventType, gate_name: gateName },
      });
      setResult(res);
      if (onScan) onScan();
    } catch (err) {
      setError(err.message);
    } finally {
      setScanning(false);
    }
  };

  const startCamera = async () => {
    setError("");
    if (!("BarcodeDetector" in window)) {
      setError("Camera QR decoding is not supported in this browser. Paste the token or use a USB QR scanner.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      streamRef.current = stream;
      setCameraActive(true);
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      const detector = new window.BarcodeDetector({ formats: ["qr_code"] });
      const tick = async () => {
        if (!streamRef.current || !videoRef.current) return;
        try {
          const codes = await detector.detect(videoRef.current);
          if (codes.length > 0 && codes[0].rawValue) {
            setToken(codes[0].rawValue);
            stopCamera();
            await submitScan(codes[0].rawValue);
            return;
          }
        } catch {
          // keep polling
        }
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    } catch (err) {
      setError(`Unable to start camera: ${err.message}`);
      stopCamera();
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Gate QR Scanner</h2>
          <p>Verify a visitor pass token by SHA-256 hash. Every attempt (allowed or denied) is logged in <code>scan_events</code>.</p>
        </div>
      </div>

      <div className="card" style={{ maxWidth: 640 }}>
        {error && <div className="alert alert-bad">{error}</div>}
        {result && (
          <div className={`alert ${result.result === "allowed" ? "alert-ok" : "alert-bad"}`}>
            <strong style={{ textTransform: "uppercase" }}>
              {result.result} ({result.event_type})
            </strong>{" "}
            — {result.reason}
            {result.visit && (
              <div style={{ marginTop: 6, fontSize: 13 }}>
                Visitor: <strong>{result.visit.visitor_name}</strong> · Host: {result.visit.employee_name} ({result.visit.department_name})
              </div>
            )}
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            submitScan();
          }}
        >
          <div className="form-grid">
            <div className="field">
              <label>Event Type</label>
              <select value={eventType} onChange={(e) => setEventType(e.target.value)}>
                <option value="entry">Entry (Check In)</option>
                <option value="exit">Exit (Check Out)</option>
              </select>
            </div>
            <div className="field">
              <label>Gate Name</label>
              <input value={gateName} onChange={(e) => setGateName(e.target.value)} />
            </div>
          </div>

          <div className="field">
            <label>QR Pass Token (paste or scan via handheld reader)</label>
            <input
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Paste raw token from approved QR pass..."
              className="mono"
              required
            />
          </div>

          <div className="actions">
            <button className="btn" disabled={scanning}>
              {scanning ? "Verifying..." : "Verify & Record Scan"}
            </button>
            {!cameraActive ? (
              <button type="button" className="btn btn-outline" onClick={startCamera}>
                Scan with Camera
              </button>
            ) : (
              <button type="button" className="btn btn-danger" onClick={stopCamera}>
                Stop Camera
              </button>
            )}
          </div>
        </form>

        {cameraActive && (
          <video
            ref={videoRef}
            style={{ width: "100%", borderRadius: 8, marginTop: 14, border: "1px solid #dce3ec" }}
            muted
            playsInline
          />
        )}
      </div>
    </div>
  );
}
