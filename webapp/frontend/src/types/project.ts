export interface LineModel {
  text: string;
  x0: number; y0: number; x1: number; y1: number;
  font_size_pt: number;
  bold: boolean; italic: boolean;
  color_hex: string;
}

export interface Paragraph {
  id: string;
  text: string;
  x0: number; y0: number; x1: number; y1: number;
  font_size_pt: number;
  bold: boolean; italic: boolean;
  color_hex: string;
  lines: LineModel[];
}

export interface Page {
  page: number;
  width_pt: number;
  height_pt: number;
  bg_image: string;
  paragraphs: Paragraph[];
}

export interface Project {
  project_id: string;
  pdf_filename: string;
  source_lang: string;
  target_lang: string;
  pages: Page[];
}

export const LANGUAGES: { code: string; label: string }[] = [
  { code: 'en', label: 'English' },
  { code: 'no', label: 'Norwegian' },
  { code: 'sv', label: 'Swedish' },
  { code: 'da', label: 'Danish' },
  { code: 'de', label: 'German' },
  { code: 'fr', label: 'French' },
  { code: 'es', label: 'Spanish' },
  { code: 'it', label: 'Italian' },
  { code: 'pt', label: 'Portuguese' },
  { code: 'nl', label: 'Dutch' },
  { code: 'ru', label: 'Russian' },
  { code: 'pl', label: 'Polish' },
  { code: 'zh', label: 'Chinese (Simplified)' },
  { code: 'ja', label: 'Japanese' },
  { code: 'ko', label: 'Korean' },
  { code: 'ar', label: 'Arabic' },
  { code: 'hi', label: 'Hindi' },
  { code: 'tr', label: 'Turkish' },
  { code: 'fi', label: 'Finnish' },
];
