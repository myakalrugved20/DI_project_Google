interface Props {
  pageIndex: number;
  total: number;
  onChange: (i: number) => void;
}

export default function PageNavigator({ pageIndex, total, onChange }: Props) {
  return (
    <div className="page-nav">
      <button
        disabled={pageIndex <= 0}
        onClick={() => onChange(pageIndex - 1)}
      >‹ Prev</button>
      <span className="muted">Page {pageIndex + 1} / {total}</span>
      <button
        disabled={pageIndex >= total - 1}
        onClick={() => onChange(pageIndex + 1)}
      >Next ›</button>
    </div>
  );
}
