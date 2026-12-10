import * as React from 'react';
import { MenuItem, Typography } from '@mui/material';

type Format = 'pdf' | 'docx' | 'json';
const labels: Record<Format, string> = { pdf: 'PDF 파일 저장', docx: 'Word 파일 저장', json: 'JSON 파일 저장' };
const pending = '보고서를 생성하고 있습니다.';

export function ReportFileMenu({ sessionId, storeId, preview }: {
  sessionId?: string | null; storeId?: string | null;
  preview?: (format: Format) => Promise<void>;
}) {
  const [open, setOpen] = React.useState(false);
  const [status, setStatus] = React.useState('');
  const inflight = React.useRef<AbortController | null>(null);
  React.useEffect(() => () => inflight.current?.abort(), [sessionId, storeId]);
  async function download(format: Format) {
    if (inflight.current || !sessionId || !storeId) return;
    const controller = new AbortController();
    inflight.current = controller;
    setStatus(pending);
    try {
      if (preview) await preview(format);
      else {
        const response = await fetch('/api/ai/sessions/' + encodeURIComponent(sessionId) + '/report/' + format +
          '?store_id=' + encodeURIComponent(storeId), { method: 'POST', credentials: 'include', signal: controller.signal });
        if (!response.ok) throw new Error();
        const name = response.headers.get('Content-Disposition')?.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
        if (!name) throw new Error();
        const blob = await response.blob();
        if (controller.signal.aborted) return;
        if (!blob.size) throw new Error();
        const link = document.createElement('a');
        const url = URL.createObjectURL(blob);
        link.href = url;
        link.download = decodeURIComponent(name);
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 60000);
      }
      if (!controller.signal.aborted) setStatus('파일 다운로드 준비가 완료되었습니다.');
    } catch {
      if (!controller.signal.aborted) setStatus('보고서를 생성하지 못했습니다. 다시 시도해 주세요.');
    } finally { inflight.current = null; }
  }
  return <>
    <MenuItem component="button" type="button" disabled={!sessionId || !storeId} aria-expanded={open}
      onClick={() => setOpen(!open)}>파일로 저장 <span aria-hidden="true" style={{ marginLeft: 'auto' }}>›</span></MenuItem>
    {open && Object.entries(labels).map(([format, label]) =>
      <MenuItem component="button" type="button" key={format} disabled={status === pending} sx={{ pl: 3 }}
        onClick={() => void download(format as Format)}>{label}</MenuItem>)}
    {status && <Typography component="div" role="status" sx={{ px: 2, py: 1, fontSize: 12, maxWidth: 240, whiteSpace: 'normal' }}>{status}</Typography>}
  </>;
}
