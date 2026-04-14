import axios from 'axios';
import type { Page, Project } from '../types/project';

const API = axios.create({ baseURL: '/api' });

export async function uploadPdf(
  file: File,
  sourceLang: string,
  targetLang: string,
): Promise<Project> {
  const fd = new FormData();
  fd.append('file', file);
  fd.append('source_lang', sourceLang);
  fd.append('target_lang', targetLang);
  const { data } = await API.post<Project>('/upload', fd, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return data;
}

export async function getProject(id: string): Promise<Project> {
  const { data } = await API.get<Project>(`/project/${id}`);
  return data;
}

export async function saveLayout(projectId: string, pages: Page[]): Promise<void> {
  await API.post('/save-layout', { project_id: projectId, pages });
}

export async function retranslate(
  projectId: string, sourceLang: string, targetLang: string,
): Promise<Project> {
  const { data } = await API.post<Project>('/translate', {
    project_id: projectId, source_lang: sourceLang, target_lang: targetLang,
  });
  return data;
}

export function downloadUrl(projectId: string): string {
  return `/api/download/${projectId}`;
}

export function assetUrl(projectId: string, assetPath: string): string {
  return `/static/projects/${projectId}/${assetPath}`;
}

export function pdfUrl(projectId: string): string {
  return `/static/projects/${projectId}/source.pdf`;
}
