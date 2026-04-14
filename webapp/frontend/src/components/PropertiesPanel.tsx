import type { Paragraph } from '../types/project';

interface Props {
  block: Paragraph | null;
  onChange: (patch: Partial<Paragraph>) => void;
}

export default function PropertiesPanel({ block, onChange }: Props) {
  if (!block) {
    return (
      <div className="props empty">
        Click a block in the editor to edit its properties.
      </div>
    );
  }
  return (
    <div className="props">
      <label>Font size (pt)
        <input
          type="number" step="0.5" min="4" max="96"
          value={Number(block.font_size_pt.toFixed(2))}
          onChange={(e) => onChange({ font_size_pt: parseFloat(e.target.value) || 11 })}
        />
      </label>
      <label>Color
        <input
          type="color"
          value={`#${block.color_hex}`}
          onChange={(e) => onChange({ color_hex: e.target.value.replace('#', '') })}
        />
      </label>
      <div className="row">
        <button
          style={{ flex: 1, fontWeight: block.bold ? 700 : 400 }}
          onClick={() => onChange({ bold: !block.bold })}
        >B</button>
        <button
          style={{ flex: 1, fontStyle: block.italic ? 'italic' : 'normal' }}
          onClick={() => onChange({ italic: !block.italic })}
        >I</button>
      </div>
      <label>Text
        <textarea
          rows={6}
          value={block.text}
          onChange={(e) => onChange({ text: e.target.value })}
          style={{
            background: 'var(--panel-2)', color: 'var(--text)',
            border: '1px solid var(--border)', borderRadius: 4,
            padding: 6, fontSize: 12, resize: 'vertical',
          }}
        />
      </label>
      <div style={{ color: 'var(--muted)', fontSize: 11 }}>
        Double-click a block to edit inline, drag to move, SE handle to resize.
      </div>
    </div>
  );
}
