import { useState } from 'react';
import { LANGUAGES } from '../types/project';
import { uploadPdf } from '../api/client';
import type { Project } from '../types/project';

interface Props {
  onReady: (project: Project) => void;
}

export default function UploadScreen({ onReady }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [src, setSrc] = useState('auto');
  const [dst, setDst] = useState('en');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const submit = async () => {
    if (!file) return;
    setBusy(true); setErr(null);
    try {
      const project = await uploadPdf(file, src, dst);
      onReady(project);
    } catch (e: any) {
      setErr(e?.response?.data?.detail || e.message || 'Upload failed');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="upload-screen">
      <div className="upload-card">
        <h1>Scanned PDF → Editable DOCX</h1>
        <p>Upload a scanned PDF. We'll OCR it, translate it, and open a two-pane editor.</p>

        <label>
          PDF file
          <input
            type="file"
            accept="application/pdf,.pdf"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            disabled={busy}
          />
        </label>

        <div style={{ display: 'flex', gap: 12 }}>
          <label style={{ flex: 1 }}>
            Source language
            <select value={src} onChange={(e) => setSrc(e.target.value)} disabled={busy}>
              <option value="auto">Auto-detect</option>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>{l.label}</option>
              ))}
            </select>
          </label>
          <label style={{ flex: 1 }}>
            Target language
            <select value={dst} onChange={(e) => setDst(e.target.value)} disabled={busy}>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>{l.label}</option>
              ))}
            </select>
          </label>
        </div>

        {err && <div style={{ color: 'var(--danger)', fontSize: 12 }}>{err}</div>}

        <button className="primary" disabled={!file || busy} onClick={submit}>
          {busy ? 'Converting… (OCR + translate can take ~30s)' : 'Convert'}
        </button>
      </div>
    </div>
  );
}
