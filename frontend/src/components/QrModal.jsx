import React, { useState } from "react";

export default function QrModal({ qrPass, visit, onClose }) {
  const [copied, setCopied] = useState(false);
  if (!qrPass) return null;

  const copyToken = async () => {
    try {
      await navigator.clipboard.writeText(qrPass.raw_token);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h3 style={{ marginTop: 0 }}>Visitor QR Pass</h3>
        {visit && (
          <p style={{ margin: "0 0 8px", color: "#5a6b80", fontSize: 13.5 }}>
            <strong>{visit.visitor_name}</strong> → {visit.employee_name} ({visit.department_code})
          </p>
        )}
        <img src={qrPass.qr_data_url} alt="Visitor QR Pass" />
        <div className="token-box">
          <div style={{ fontSize: 11, color: "#5a6b80", marginBottom: 4 }}>
            Raw Token (shown once — only SHA-256 hash is stored in DB)
          </div>
          <div className="mono">{qrPass.raw_token}</div>
        </div>
        <p style={{ fontSize: 12, color: "#5a6b80", margin: "6px 0 14px" }}>
          Expires (UTC): <strong>{qrPass.expires_at}</strong>
        </p>
        <div className="actions no-print" style={{ justifyContent: "center" }}>
          <button className="btn btn-sm" onClick={copyToken}>
            {copied ? "Copied!" : "Copy Token"}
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
