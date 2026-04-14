import { useEffect, useRef, useState } from 'react';
import UploadScreen from './components/UploadScreen';
import Toolbar from './components/Toolbar';
import DocEditor from './components/DocEditor';
import PdfViewer from './components/PdfViewer';
import PropertiesPanel from './components/PropertiesPanel';
import PageNavigator from './components/PageNavigator';
import { useProject } from './hooks/useProject';
import { pdfUrl } from './api/client';

export default function App() {
  const p = useProject();
  const [zoom, setZoom] = useState(1);
  const editorPaneRef = useRef<HTMLDivElement | null>(null);
  const [paneSize, setPaneSize] = useState({ w: 700, h: 800 });

  useEffect(() => {
    if (!editorPaneRef.current) return;
    const el = editorPaneRef.current;
    const update = () => setPaneSize({ w: el.clientWidth, h: el.clientHeight });
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, [p.project]);

  if (!p.project) {
    return <UploadScreen onReady={(proj) => p.setProject(proj)} />;
  }

  const selected = p.currentPage?.paragraphs.find((b) => b.id === p.selectedBlock) ?? null;

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <Toolbar
        project={p.project}
        onProjectUpdate={(proj) => p.setProject(proj)}
        onNewUpload={() => { p.setProject(null); p.setSelectedBlock(null); }}
        onUndo={p.undo}
        onRedo={p.redo}
        onSave={p.persist}
        canUndo={p.canUndo}
        canRedo={p.canRedo}
        zoom={zoom}
        setZoom={setZoom}
      />
      <div className="workspace">
        <div className="pane sidebar">
          <div className="pane-header">Block properties</div>
          <PropertiesPanel
            block={selected}
            onChange={(patch) =>
              p.selectedBlock && p.updateBlock(p.pageIndex, p.selectedBlock, patch)
            }
          />
        </div>
        <div className="pane">
          <div className="pane-header">Original PDF</div>
          <PdfViewer url={pdfUrl(p.project.project_id)} pageIndex={p.pageIndex} />
        </div>
        <div className="pane" ref={editorPaneRef}>
          <div className="pane-header">Editable translation</div>
          {p.currentPage && (
            <DocEditor
              projectId={p.project.project_id}
              page={p.currentPage}
              zoom={zoom}
              containerWidth={paneSize.w}
              containerHeight={paneSize.h}
              selectedBlock={p.selectedBlock}
              onSelect={p.setSelectedBlock}
              onBlockChange={(id, patch) => p.updateBlock(p.pageIndex, id, patch)}
            />
          )}
        </div>
      </div>
      <PageNavigator
        pageIndex={p.pageIndex}
        total={p.project.pages.length}
        onChange={p.setPageIndex}
      />
    </div>
  );
}
