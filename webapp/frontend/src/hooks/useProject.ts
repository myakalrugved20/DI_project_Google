import { useCallback, useRef, useState } from 'react';
import type { Page, Paragraph, Project } from '../types/project';
import { saveLayout } from '../api/client';

const MAX_HISTORY = 50;

export function useProject() {
  const [project, setProject] = useState<Project | null>(null);
  const [pageIndex, setPageIndex] = useState(0);
  const [selectedBlock, setSelectedBlock] = useState<string | null>(null);
  const history = useRef<Project[]>([]);
  const future = useRef<Project[]>([]);

  const snapshot = useCallback((p: Project) => {
    history.current.push(JSON.parse(JSON.stringify(p)));
    if (history.current.length > MAX_HISTORY) history.current.shift();
    future.current = [];
  }, []);

  const mutate = useCallback(
    (fn: (p: Project) => void) => {
      setProject((prev) => {
        if (!prev) return prev;
        snapshot(prev);
        const next: Project = JSON.parse(JSON.stringify(prev));
        fn(next);
        return next;
      });
    },
    [snapshot],
  );

  const undo = () => {
    setProject((prev) => {
      if (!prev) return prev;
      const last = history.current.pop();
      if (!last) return prev;
      future.current.push(JSON.parse(JSON.stringify(prev)));
      return last;
    });
  };
  const redo = () => {
    setProject((prev) => {
      if (!prev) return prev;
      const nxt = future.current.pop();
      if (!nxt) return prev;
      history.current.push(JSON.parse(JSON.stringify(prev)));
      return nxt;
    });
  };

  const updateBlock = (pageIdx: number, blockId: string, patch: Partial<Paragraph>) => {
    mutate((p) => {
      const b = p.pages[pageIdx].paragraphs.find((x) => x.id === blockId);
      if (b) Object.assign(b, patch);
    });
  };

  const persist = async () => {
    if (!project) return;
    await saveLayout(project.project_id, project.pages);
  };

  const currentPage: Page | null = project ? project.pages[pageIndex] ?? null : null;

  return {
    project, setProject,
    pageIndex, setPageIndex,
    selectedBlock, setSelectedBlock,
    currentPage,
    updateBlock, mutate, undo, redo, persist,
    canUndo: history.current.length > 0,
    canRedo: future.current.length > 0,
  };
}
