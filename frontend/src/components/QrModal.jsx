import React, { useState } from "react";

export default function QrModal({ qrPass, visit, onClose, hideToken = false }) {
  const [copied, setCopied] = useState(false);
  if (!qrPass) return null;

  const copyToken = async () => {
    if (!qrPass.raw_token) return;
    try {
      await navigator.clipboard.writeText(qrPass.raw_token);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  const downloadQr = () => {
    const a = document.createElement("a");
    a.href = qrPass.qr_data_url;
    a.download = `sail-visit-${qrPass.visit_id || visit?.id || "pass"}-qr.png`;
    a.click();
  };

  const visitorName = visit?.visitor_name || qrPass.visit?.visitor_name;
  const employeeName = visit?.employee_name || qrPass.visit?.employee_name;
  const deptCode = visit?.department_code || qrPass.visit?.department_code;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h3 style={{ marginTop: 0 }}>Visitor QR Pass</h3>
        {visitorName && (
          <p style={{ margin: "0 0 8px", color: "#5a6b80", fontSize: 13.5 }}>
            <strong>{visitorName}</strong> → {employeeName} ({deptCode})
          </p>
        )}
        <img src={qrPass.qr_data_url} alt="Visitor QR Pass" />

        {!hideToken && qrPass.raw_token && (
          <div className="token-box">
            <div style={{ fontSize: 11, color: "#5a6b80", marginBottom: 4 }}>
              Raw Token (only SHA-256 hash is stored in DB)
            </div>
            <div className="mono">{qrPass.raw_token}</div>
          </div>
        )}

        {hideToken && (
          <p style={{ fontSize: 12.5, color: "#3b4c60", margin: "8px 0 4px" }}>
            Show or print this QR pass at the security gate for entry and exit.
          </p>
        )}

        <p style={{ fontSize: 12, color: "#5a6b80", margin: "6px 0 14px" }}>
          Expires (UTC): <strong>{qrPass.expires_at}</strong>
        </p>

        <div className="actions no-print" style={{ justifyContent: "center" }}>
          {!hideToken && qrPass.raw_token && (
            <button className="btn btn-sm" onClick={copyToken}>
              {copied ? "Copied!" : "Copy Token"}
            </button>
          )}
          <button className="btn btn-sm" onClick={downloadQr}>
            Download PNG
          </button>
          <button className="btn btn-outline btn-sm" onClick={() => window.print()}>
            Print Pass
          </button>
          <button className="btn btn-outline btn-sm" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
