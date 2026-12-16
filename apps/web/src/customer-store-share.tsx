import React from 'react';
import { IconButton, Snackbar } from '@mui/material';

// C04 매장 상세 공유. 서버 변경 없이 이미 있는 상세 주소(?page=detail&catalog_store_id=)를 그대로 보낸다.
// 받은 사람이 로그인 전이면 로그인 후 복귀(navigation-memory)로 이 매장에 돌아온다.
// 휴대폰은 기기 공유창(Web Share API), 지원하지 않는 브라우저는 링크 복사로 대신한다.

export function storeShareUrl(storeId: string) {
  const params = new URLSearchParams({ page: 'detail', catalog_store_id: storeId });
  return `${window.location.origin}${window.location.pathname}?${params.toString()}`;
}

async function copyText(text: string) {
  if (navigator.clipboard?.writeText && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  // http 개발 서버처럼 클립보드 API가 막힌 환경용 대체 경로.
  const field = document.createElement('textarea');
  field.value = text;
  field.setAttribute('readonly', '');
  field.style.position = 'fixed';
  field.style.opacity = '0';
  document.body.appendChild(field);
  field.select();
  const copied = document.execCommand('copy');
  field.remove();
  if (!copied) throw new Error('copy failed');
}

function ShareIcon() {
  // Material Design Share. 하트 아이콘과 같은 면 아이콘 계열로 맞춘다.
  return <svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M18 16.08c-.76 0-1.44.3-1.96.77L8.91 12.7c.05-.23.09-.46.09-.7s-.04-.47-.09-.7l7.05-4.11c.54.5 1.25.81 2.04.81 1.66 0 3-1.34 3-3s-1.34-3-3-3-3 1.34-3 3c0 .24.04.47.09.7L8.04 9.81C7.5 9.31 6.79 9 6 9c-1.66 0-3 1.34-3 3s1.34 3 3 3c.79 0 1.5-.31 2.04-.81l7.12 4.16c-.05.21-.08.43-.08.65 0 1.61 1.31 2.92 2.92 2.92s2.92-1.31 2.92-2.92-1.31-2.92-2.92-2.92z" />
  </svg>;
}

export function StoreShareButton({ storeId, storeName }: { storeId: string; storeName: string }) {
  const [message, setMessage] = React.useState('');
  const share = async () => {
    const url = storeShareUrl(storeId);
    if (typeof navigator.share === 'function') {
      try {
        await navigator.share({ title: `${storeName} | EatLog`, text: `EatLog에서 ${storeName} 매장을 확인해 보세요.`, url });
        return;
      } catch (error) {
        // 사용자가 공유창을 닫은 경우는 실패가 아니다.
        if (error instanceof DOMException && error.name === 'AbortError') return;
      }
    }
    try {
      await copyText(url);
      setMessage('매장 링크를 복사했어요.');
    } catch {
      setMessage('링크를 복사하지 못했어요. 주소창의 링크를 직접 복사해 주세요.');
    }
  };
  return <>
    <IconButton aria-label={`${storeName} 공유하기`} title="공유하기" onClick={() => void share()}
      sx={{ flexShrink: 0, width: 40, height: 40, color: '#94A3B8', transition: 'transform .15s', '&:active': { transform: 'scale(.88)' } }}>
      <ShareIcon />
    </IconButton>
    <Snackbar open={Boolean(message)} autoHideDuration={2200} onClose={(_event, reason) => { if (reason !== 'clickaway') setMessage(''); }}
      anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }} sx={{ bottom: { xs: 150 } }} message={message} />
  </>;
}
