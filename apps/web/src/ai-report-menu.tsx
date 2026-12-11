import * as React from 'react';
import { MenuItem, Typography, SvgIcon } from '@mui/material';

type Format = 'pdf' | 'docx' | 'json';
const labels: Record<Format, string> = { pdf: 'PDF 파일 저장', docx: 'Word 파일 저장', json: 'JSON 파일 저장' };
const pending = '보고서를 생성하고 있습니다.';
const retryNotice = '보고서를 생성하지 못했습니다. 다시 시도해 주세요.';

export function ReportFileMenu({ sessionId, storeId, preview, menuOpen = true, floating = false }: {
  sessionId?: string | null; storeId?: string | null;
  menuOpen?: boolean; floating?: boolean;
  preview?: (format: Format) => Promise<void>;
}) {
  const [open, setOpen] = React.useState(false);
  React.useEffect(() => { if (!menuOpen) setOpen(false); }, [menuOpen]);
  const [status, setStatus] = React.useState('');
  const failedSession = React.useRef<string | null>(null);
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
          '?store_id=' + encodeURIComponent(storeId) + (failedSession.current === sessionId || status === retryNotice ? '&use_saved_evidence=true' : ''), { method: 'POST', credentials: 'include', signal: controller.signal });
        if (!response.ok) {
          if (response.status === 503) failedSession.current = sessionId;
          throw new Error();
        }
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
        window.dispatchEvent(new CustomEvent('eatlog:report-saved', { detail: sessionId }));
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 60000);
      }
      failedSession.current = null;
      if (!controller.signal.aborted) setStatus('파일 다운로드 준비가 완료되었습니다.');
    } catch {
      if (!controller.signal.aborted) setStatus(retryNotice);
    } finally { inflight.current = null; }
  }
  return <>
    <MenuItem component="button" type="button" disableRipple={floating} disabled={!sessionId || !storeId} aria-expanded={open}
      onClick={() => setOpen(!open)}><SvgIcon sx={{ fontSize: 19, mr: 1 }}><path d="M5 20h14v-2H5zm7-4 6-6h-4V3h-4v7H6z" /></SvgIcon>파일로 저장
      <SvgIcon sx={{ fontSize: 18, ml: 'auto', transform: open ? 'rotate(180deg)' : undefined }}><path d="m6 9 6 6 6-6" fill="none" stroke="currentColor" strokeWidth="2" /></SvgIcon></MenuItem>
    {open && Object.entries(labels).map(([format, label]) =>
      <MenuItem component="button" type="button" disableRipple={floating} key={format} disabled={status === pending} sx={floating ? undefined : { '&&': { pl: 3.5, bgcolor: '#f3f5f7' } }}
        onClick={() => void download(format as Format)}><SvgIcon sx={{ fontSize: 18, mr: 1, color: {pdf:'#b42318',docx:'#175ea6',json:'#267348'}[format] }}><path d="M5 2h9l5 5v15H5zm9 2v5h4M8 13h8m-8 4h6" fill="none" stroke="currentColor" strokeWidth="1.6" /></SvgIcon>{label}
        {floating && <SvgIcon aria-hidden="true" sx={{ color: '#64748b' }}><path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></SvgIcon>}
      </MenuItem>)}
    {status && <Typography component="div" role="status" sx={{ px: 2, py: 1, fontSize: 12, maxWidth: 240, whiteSpace: 'normal' }}>{status}</Typography>}
  </>;
}
