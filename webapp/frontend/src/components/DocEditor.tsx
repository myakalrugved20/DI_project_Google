import { useMemo } from 'react';
import type { Page, Paragraph } from '../types/project';
import { assetUrl } from '../api/client';
import TextBlock from './TextBlock';

interface Props {
  projectId: string;
  page: Page;
  zoom: number;
  containerWidth: number;
  containerHeight: number;
  selectedBlock: string | null;
  onSelect: (id: string | null) => void;
  onBlockChange: (id: string, patch: Partial<Paragraph>) => void;
}

export default function DocEditor({
  projectId, page, zoom, containerWidth, containerHeight,
  selectedBlock, onSelect, onBlockChange,
}: Props) {
  // Fit both width AND height, then apply zoom.
  const baseScale = useMemo(() => {
    const availW = Math.max(200, containerWidth - 40);
    const availH = Math.max(200, containerHeight - 80);
    const sW = availW / page.width_pt;
    const sH = availH / page.height_pt;
    return Math.min(sW, sH);
  }, [containerWidth, containerHeight, page.width_pt, page.height_pt]);
  const scale = baseScale * zoom;

  const pxW = page.width_pt * scale;
  const pxH = page.height_pt * scale;

  return (
    <div
      className="editor-canvas"
      style={{ width: pxW, height: pxH }}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onSelect(null);
      }}
    >
      <img
        className="bg"
        src={assetUrl(projectId, page.bg_image)}
        draggable={false}
        alt="page background"
      />
      {page.paragraphs.map((b) => (
        <TextBlock
          key={b.id}
          block={b}
          pageW={page.width_pt}
          pageH={page.height_pt}
          scale={scale}
          selected={selectedBlock === b.id}
          onSelect={() => onSelect(b.id)}
          onChange={(patch) => onBlockChange(b.id, patch)}
        />
      ))}
    </div>
  );
}
