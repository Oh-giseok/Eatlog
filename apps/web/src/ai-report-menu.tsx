import * as React from 'react';
import { MenuItem, Typography, SvgIcon } from '@mui/material';

type Format = 'pdf' | 'docx' | 'json';
const labels: Record<Format, string> = { pdf: 'PDF로 저장', docx: 'Word로 저장', json: 'JSON으로 저장' };
const pending = '보고서 저장 중...';
const retryNotice = '보고서를 저장하지 못했습니다. 다시 시도해 주세요.';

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
  async function save(format: Format) {
    if (inflight.current || !sessionId || !storeId) return;
    const controller = new AbortController();
    inflight.current = controller;
    setStatus(pending);
    let refreshed = false;
    let reused = false;
    try {
      if (preview) await preview(format);
      else {
        const response = await fetch('/api/ai/sessions/' + encodeURIComponent(sessionId) + '/report/' + format +
          '?metadata=true&store_id=' + encodeURIComponent(storeId) + (failedSession.current === sessionId || status === retryNotice ? '&use_saved_evidence=true' : ''), { method: 'POST', credentials: 'include', signal: controller.signal });
        if (!response.ok) {
          if (response.status === 503) failedSession.current = sessionId;
          const body = await response.json().catch(() => ({}));
          const code = body?.error?.code ?? body?.detail?.code;
          throw new Error(code === 'AI_REPORT_RENDERER_OUTDATED' ? '최신 보고서 생성기로 전환 중입니다. 잠시 후 다시 저장해 주세요.' : code === 'AI_REPORT_EMPTY' ? '분석할 대화 내용이 없습니다.' : response.status === 403 ? '보고서를 저장할 권한이 없습니다.' :
            [401,404].includes(response.status) ? '대화 또는 로그인 세션을 다시 확인해 주세요.' : retryNotice);
        }
        const file = await response.json();
        if (controller.signal.aborted) return;
        if (!file.report_id || !file.filename || file.format !== format) throw new Error(retryNotice);
        reused = file.reused;
        refreshed = file.refreshed;
        window.dispatchEvent(new CustomEvent('eatlog:report-saved', { detail: file.record_id }));
      }
      failedSession.current = null;
      if (!controller.signal.aborted) setStatus((reused ? '기존 저장본을 재사용했습니다.' : refreshed ? '기존 보고서를 최신 버전으로 갱신했습니다.' : '보고서가 저장되었습니다.') + ' 저장된 보고서는 분석 리포트의 분석 산출물에서 확인하실 수 있습니다.');
    } catch (error) {
      if (!controller.signal.aborted) setStatus(error instanceof Error && error.message.endsWith('.') ? error.message : retryNotice);
    } finally { inflight.current = null; }
  }
  return <>
    <MenuItem component="button" type="button" disableRipple={floating} disabled={!sessionId || !storeId} aria-expanded={open}
      onClick={() => setOpen(!open)}><SvgIcon sx={{ fontSize: 19, mr: 1 }}><path d="M4 3h13l4 4v14H3V3zm3 2v5h9V5zm0 9v5h10v-5z" /></SvgIcon>보고서 저장
      <SvgIcon sx={{ fontSize: 18, ml: 'auto', transform: open ? 'rotate(180deg)' : undefined }}><path d="m6 9 6 6 6-6" fill="none" stroke="currentColor" strokeWidth="2" /></SvgIcon></MenuItem>
    {open && Object.entries(labels).map(([format, label]) =>
      <MenuItem component="button" type="button" disableRipple={floating} key={format} disabled={status === pending} sx={floating ? undefined : { '&&': { pl: 3.5, bgcolor: '#f3f5f7' } }}
        onClick={() => void save(format as Format)}><SvgIcon sx={{ fontSize: 18, mr: 1, color: {pdf:'#b42318',docx:'#175ea6',json:'#267348'}[format] }}><path d="M5 2h9l5 5v15H5zm9 2v5h4M8 13h8m-8 4h6" fill="none" stroke="currentColor" strokeWidth="1.6" /></SvgIcon>{label}
        {floating && <SvgIcon aria-hidden="true" sx={{ color: '#64748b' }}><path d="M5 3h11l4 4v14H4V3z M8 3v6h7V3 M8 14h8v7H8z" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></SvgIcon>}
      </MenuItem>)}
    {status && <Typography component="div" role="status" sx={{ px: 2, py: 1, fontSize: 12, maxWidth: 240, whiteSpace: 'normal' }}>{status}</Typography>}
  </>;
}
