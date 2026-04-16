import { useState } from 'react';
import type { Project } from '../types/project';
import { LANGUAGES } from '../types/project';
import { downloadUrl, retranslate } from '../api/client';

const FEEDBACK_URL = 'https://docs.google.com/forms/d/e/1FAIpQLSevS4pxpTX9pTEH1j9_rV88lB6O0ILXa0JxWqiokckHCt5jVg/viewform?usp=publish-editor';

interface Props {
  project: Project;
  onProjectUpdate: (p: Project) => void;
  onNewUpload: () => void;
  onUndo: () => void;
  onRedo: () => void;
  onSave: () => Promise<void>;
  canUndo: boolean;
  canRedo: boolean;
  zoom: number;
  setZoom: (z: number) => void;
}

export default function Toolbar({
  project, onProjectUpdate, onNewUpload, onUndo, onRedo, onSave,
  canUndo, canRedo, zoom, setZoom,
}: Props) {
  const [target, setTarget] = useState(project.target_lang);
  const [busy, setBusy] = useState(false);

  const doTranslate = async () => {
    setBusy(true);
    try {
      const updated = await retranslate(project.project_id, 'auto', target);
      onProjectUpdate(updated);
    } catch (e: any) {
      alert(e?.response?.data?.detail || e.message || 'Translation failed');
    } finally { setBusy(false); }
  };

  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  const doSave = async () => {
    setSaving(true);
    try {
      await onSave();
      setSaved(true);
      setTimeout(() => setSaved(false), 1500);
    } finally { setSaving(false); }
  };

  const doDownload = async () => {
    setSaving(true);
    try {
      await onSave();
    } finally { setSaving(false); }
    window.location.href = downloadUrl(project.project_id);
  };

  return (
    <div className="toolbar">
      <div className="title">{project.pdf_filename}</div>
      <span className="muted">{project.pages.length} page{project.pages.length > 1 ? 's' : ''}</span>
      <div className="spacer" />
      <button onClick={onUndo} disabled={!canUndo}>↶ Undo</button>
      <button onClick={onRedo} disabled={!canRedo}>↷ Redo</button>
      <span className="muted">Zoom</span>
      <button onClick={() => setZoom(Math.max(0.25, zoom - 0.1))}>−</button>
      <span style={{ minWidth: 44, textAlign: 'center' }}>{Math.round(zoom * 100)}%</span>
      <button onClick={() => setZoom(Math.min(3, zoom + 0.1))}>+</button>
      <select value={target} onChange={(e) => setTarget(e.target.value)}>
        {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
      </select>
      <button onClick={doTranslate} disabled={busy}>{busy ? 'Translating…' : 'Re-translate'}</button>
      <button onClick={doSave} disabled={saving}>
        {saving ? 'Saving…' : saved ? 'Saved ✓' : 'Save'}
      </button>
      <button className="primary" onClick={doDownload} disabled={saving}>Download .docx</button>
      <button onClick={onNewUpload}>New</button>
      <button onClick={() => window.open(FEEDBACK_URL, '_blank', 'noopener,noreferrer')}>Feedback</button>
    </div>
  );
}
