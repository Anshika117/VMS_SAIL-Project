import React, { useEffect, useRef, useState } from "react";
import jsQR from "jsqr";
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
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const fileRef = useRef(null);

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

  const handleImageUpload = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setError("");
    setResult(null);
    const img = new Image();
    const url = URL.createObjectURL(file);
    img.onload = async () => {
      try {
        const canvas = document.createElement("canvas");
        canvas.width = img.width;
        canvas.height = img.height;
        const ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0);
        const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
        const code = jsQR(imageData.data, imageData.width, imageData.height);
        if (!code?.data) {
          setError("No QR code found in the selected image.");
          return;
        }
        setToken(code.data);
        await submitScan(code.data);
      } finally {
        URL.revokeObjectURL(url);
      }
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      setError("Could not read the selected image file.");
    };
    img.src = url;
  };

  const startCamera = async () => {
    setError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      streamRef.current = stream;
      setCameraActive(true);
      // Wait a tick for the video element to mount
      requestAnimationFrame(async () => {
        if (!videoRef.current || !streamRef.current) return;
        videoRef.current.srcObject = streamRef.current;
        await videoRef.current.play();

        const tick = async () => {
          if (!streamRef.current || !videoRef.current) return;
          const video = videoRef.current;
          const canvas = canvasRef.current;
          if (video.readyState === video.HAVE_ENOUGH_DATA && canvas) {
            canvas.width = video.videoWidth;
            canvas.height = video.videoHeight;
            const ctx = canvas.getContext("2d");
            ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
            const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
            const code = jsQR(imageData.data, imageData.width, imageData.height);
            if (code?.data) {
              setToken(code.data);
              stopCamera();
              await submitScan(code.data);
              return;
            }
          }
          requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      });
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
            <label>QR Pass Token (scan via camera, upload QR PNG, or paste token)</label>
            <input
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Scan QR pass or paste token..."
              className="mono"
              required
            />
          </div>

          <div className="actions">
            <button className="btn" disabled={scanning}>
              {scanning ? "Verifying..." : "Verify & Record Scan"}
            </button>
            <button type="button" className="btn btn-outline" onClick={() => fileRef.current?.click()}>
              Upload QR Image
            </button>
            <input
              ref={fileRef}
              type="file"
              accept="image/*"
              style={{ display: "none" }}
              onChange={handleImageUpload}
            />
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
        <canvas ref={canvasRef} style={{ display: "none" }} />
      </div>
    </div>
  );
}
