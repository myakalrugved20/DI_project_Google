import { useEffect, useRef, useState } from 'react';
import type { Paragraph } from '../types/project';

type Handle = 'n' | 's' | 'e' | 'w' | 'ne' | 'nw' | 'se' | 'sw';

interface Props {
  block: Paragraph;
  pageW: number;
  pageH: number;
  scale: number;
  selected: boolean;
  onSelect: () => void;
  onChange: (patch: Partial<Paragraph>) => void;
}

const HANDLE_POSITIONS: Handle[] = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
const HANDLE_CURSOR: Record<Handle, string> = {
  n: 'ns-resize', s: 'ns-resize', e: 'ew-resize', w: 'ew-resize',
  ne: 'nesw-resize', sw: 'nesw-resize', nw: 'nwse-resize', se: 'nwse-resize',
};

export default function TextBlock({ block, pageW, pageH, scale, selected, onSelect, onChange }: Props) {
  const [editing, setEditing] = useState(false);
  const ref = useRef<HTMLDivElement | null>(null);

  const left = block.x0 * pageW * scale;
  const top = block.y0 * pageH * scale;
  const width = (block.x1 - block.x0) * pageW * scale;
  const height = (block.y1 - block.y0) * pageH * scale;
  const fontPx = block.font_size_pt * scale;

  useEffect(() => {
    if (!ref.current || editing) return;
    if (ref.current.innerText !== block.text) ref.current.innerText = block.text;
  }, [block.text, editing]);

  useEffect(() => {
    if (editing && ref.current) {
      if (ref.current.innerText !== block.text) ref.current.innerText = block.text;
      ref.current.focus();
      const range = document.createRange();
      range.selectNodeContents(ref.current);
      range.collapse(false);
      const sel = window.getSelection();
      sel?.removeAllRanges();
      sel?.addRange(range);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editing]);

  const startDrag = (e: React.MouseEvent) => {
    if (editing) return;
    e.preventDefault();
    onSelect();
    const startX = e.clientX;
    const startY = e.clientY;
    const { x0, y0, x1, y1 } = block;
    const w = x1 - x0;
    const h = y1 - y0;
    const move = (ev: MouseEvent) => {
      const dx = (ev.clientX - startX) / (pageW * scale);
      const dy = (ev.clientY - startY) / (pageH * scale);
      const nx0 = Math.min(Math.max(0, x0 + dx), 1 - w);
      const ny0 = Math.min(Math.max(0, y0 + dy), 1 - h);
      onChange({ x0: nx0, y0: ny0, x1: nx0 + w, y1: ny0 + h });
    };
    const up = () => {
      window.removeEventListener('mousemove', move);
      window.removeEventListener('mouseup', up);
    };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
  };

  const startResize = (handle: Handle) => (e: React.MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();
    onSelect();
    const startX = e.clientX;
    const startY = e.clientY;
    const { x0, y0, x1, y1 } = block;
    const move = (ev: MouseEvent) => {
      const dx = (ev.clientX - startX) / (pageW * scale);
      const dy = (ev.clientY - startY) / (pageH * scale);
      let nx0 = x0, ny0 = y0, nx1 = x1, ny1 = y1;
      if (handle.includes('w')) nx0 = Math.min(Math.max(0, x0 + dx), x1 - 0.01);
      if (handle.includes('e')) nx1 = Math.max(Math.min(1, x1 + dx), x0 + 0.01);
      if (handle.includes('n')) ny0 = Math.min(Math.max(0, y0 + dy), y1 - 0.01);
      if (handle.includes('s')) ny1 = Math.max(Math.min(1, y1 + dy), y0 + 0.01);
      onChange({ x0: nx0, y0: ny0, x1: nx1, y1: ny1 });
    };
    const up = () => {
      window.removeEventListener('mousemove', move);
      window.removeEventListener('mouseup', up);
    };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
  };

  const finishEdit = () => {
    if (!editing) return;
    const newText = ref.current?.innerText ?? block.text;
    setEditing(false);
    if (newText !== block.text) onChange({ text: newText });
  };

  const handlePos = (h: Handle): { left: number; top: number } => {
    const hx = h.includes('w') ? left : h.includes('e') ? left + width : left + width / 2;
    const hy = h.includes('n') ? top : h.includes('s') ? top + height : top + height / 2;
    return { left: hx - 4, top: hy - 4 };
  };

  return (
    <>
      <div
        ref={ref}
        className={`text-block${selected ? ' selected' : ''}`}
        contentEditable={editing}
        suppressContentEditableWarning
        style={{
          left, top, width, height,
          fontSize: fontPx,
          fontWeight: block.bold ? 700 : 400,
          fontStyle: block.italic ? 'italic' : 'normal',
          color: `#${block.color_hex}`,
          fontFamily: 'Times New Roman, serif',
          cursor: editing ? 'text' : 'move',
        }}
        onMouseDown={startDrag}
        onClick={onSelect}
        onDoubleClick={() => setEditing(true)}
        onBlur={finishEdit}
        onKeyDown={(e) => {
          if (e.key === 'Escape') { e.preventDefault(); finishEdit(); }
        }}
      />
      {selected && !editing && HANDLE_POSITIONS.map((h) => {
        const pos = handlePos(h);
        return (
          <div
            key={h}
            className="resize-handle"
            style={{ position: 'absolute', left: pos.left, top: pos.top, cursor: HANDLE_CURSOR[h] }}
            onMouseDown={startResize(h)}
          />
        );
      })}
    </>
  );
}
