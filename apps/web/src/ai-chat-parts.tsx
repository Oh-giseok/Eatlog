import React from 'react';
import { createPortal } from 'react-dom';
import type { AiReadView, AiWritePreview, AiMode, StoreCard } from './ai-chat-client';

const displayDate = (value: unknown) => {
  if (typeof value !== 'string') return '—';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(parsed);
};

const fieldLabels: Record<string, string> = {
  queue_number: '대기 번호', party_size: '인원', status: '상태', table_label: '배정 테이블',
  scheduled_start: '예약 시각', scheduled_end: '종료 예정', registered_at: '신청 시각',
  called_at: '호출 시각', admitted_at: '입장 시각', arrived_at: '방문 시각',
  completed_at: '이용 완료', entry_channel: '방문 경로', visit_count: '방문 건수',
  last_visited_at: '최근 방문', service_date: '이용일', wait_minutes: '대기시간',
};
const names: Record<string, string> = {
  store_reservations: '예약 조회 목록', store_reservation: '예약 상세',
  store_waitlist: '웨이팅 조회 목록', store_waitlist_entry: '웨이팅 상세',
  store_visits: '방문 조회 목록', store_visit: '방문 상세',
  store_customers: '고객 조회 목록', store_customer: '고객 정보',
  store_customer_overview: '고객 현황', store_visit_summary: '조회 기간 방문 현황',
};

function Fact({ label, value }: { label: string; value: React.ReactNode }) {
  return <div className="eatlog-ai-fact"><span>{label}</span><strong>{value}</strong></div>;
}

export function MerchantReadView({ view }: { view: AiReadView }) {
  if (view.kind === 'store_today_operations' && typeof view.reservation_count === 'number') {
    const metrics = [
      { key: 'reservation_count', label: '오늘 예약 기록', unit: '건', category: '예약' },
      { key: 'waiting_teams', label: '대기 중', unit: '팀', category: '웨이팅' },
      { key: 'called_teams', label: '호출 중', unit: '팀', category: '웨이팅' },
      { key: 'guest_count', label: '오늘 방문 인원', unit: '명', category: '방문 관리' },
      { key: 'not_admitted_reservations', label: '미입장 확정 예약', unit: '건', category: '예약' },
      { key: 'visit_count', label: '오늘 방문 건수', unit: '건', category: '방문 관리' },
    ] as const;
    const selected = metrics.filter(metric => !view.display_metrics?.length || view.display_metrics.includes(metric.key));
    const visible = selected.length ? selected : metrics;
    const title = visible.length === 1 && visible[0].key === 'not_admitted_reservations' ? '미입장 예약 현황' : visible.length === 1 ? visible[0].label : visible.every(metric => metric.category === '웨이팅') ? '오늘 웨이팅 현황' : visible.every(metric => metric.category === '방문 관리') ? '오늘 방문 현황' : '오늘 매장 현황';
    const date = view.date?.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    return <section className="eatlog-ai-read-card"><strong className="eatlog-ai-card-title"><SuggestionIcon category={visible.length === 6 ? '매장 운영' : visible[0].category} />{title}</strong><small>{date ? `${date[1]}년 ${Number(date[2])}월 ${Number(date[3])}일 기준 (한국 시간)` : '오늘 기준 (한국 시간)'}</small>
      <div className={`eatlog-ai-facts${visible.length === 1 ? ' eatlog-ai-facts-single' : ''}`}>{visible.map(metric => <div className="eatlog-ai-fact" key={metric.key}><span className="eatlog-ai-metric-label"><SuggestionIcon category={metric.category} />{metric.label}</span><strong>{typeof view[metric.key] === 'number' ? `${view[metric.key]}${metric.unit}` : '확인 불가'}</strong></div>)}</div>
      {visible.some(metric => metric.key === 'reservation_count') && <small>예약 기록에는 취소 및 노쇼 등 다른 상태도 포함될 수 있어요.</small>}
      {visible.some(metric => metric.key === 'visit_count' || metric.key === 'guest_count') && <small>방문은 실제 입장 기록만 셉니다.</small>}
      {visible.some(metric => metric.key === 'not_admitted_reservations') && <small>오늘 예약 중 확정 상태인 미입장 건만 집계합니다.</small>}
    </section>;
  }
  if (view.kind === 'store_visit_comparison' && view.current && view.previous) {
    const { current, previous } = view;
    const max = Math.max(current.guest_count, previous.guest_count, 1);
    return <section className="eatlog-ai-read-card" aria-label="기간별 방문객 비교">
      <strong>최근 {view.period_days}일 방문객 비교</strong>
      <small>한국 시간 · 완료된 날짜 기준 · 방문 건수와 인원은 별도 집계</small>
      {[[`최근 기간 (${current.start} ~ ${current.end_exclusive} 전)`, current], [`이전 기간 (${previous.start} ~ ${previous.end_exclusive} 전)`, previous]].map(([label, period]) => {
        const item = period as typeof current;
        return <div className="eatlog-ai-chart-row" key={label as string}><span>{label as string}</span><div className="eatlog-ai-chart-track"><div style={{ width: `${100 * item.guest_count / max}%` }} /></div><strong>{item.guest_count.toLocaleString('ko-KR')}명</strong><small>{item.visit_count.toLocaleString('ko-KR')}건 방문</small></div>;
      })}
      <p>{view.guest_difference === 0 ? '두 기간의 방문 인원이 같아요.' : view.guest_difference! > 0 ? `${view.guest_difference}명 더 방문했어요.` : `${Math.abs(view.guest_difference!)}명 적게 방문했어요.`} {view.guest_change_percent == null ? '이전 기간 방문 인원이 0명이어서 변화율은 표시하지 않아요.' : view.guest_change_percent === 0 ? '변화율은 0%예요.' : `이전 기간 대비 ${Math.abs(view.guest_change_percent)}% ${view.guest_change_percent > 0 ? '증가' : '감소'}했어요.`}</p>
    </section>;
  }
  if (view.kind === 'store_visit_summary' && typeof view.visit_count === 'number')
    return <section className="eatlog-ai-read-card"><strong>조회 기간 방문 현황</strong><div className="eatlog-ai-facts"><Fact label="방문 건수" value={`${view.visit_count}건`} /></div><small>{displayDate(view.start)} ~ {displayDate(view.end)} · 방문 인원과 구분한 실제 입장 기록</small></section>;
  if (view.kind === 'store_customer_overview' && typeof view.customer_count === 'number')
    return <section className="eatlog-ai-read-card"><strong>고객 현황</strong><div className="eatlog-ai-facts"><Fact label="등록된 매장 고객" value={`${view.customer_count}명`} /></div></section>;
  if (!(view.kind in names) || view.data === undefined) return null;
  const rows = Array.isArray(view.data) ? view.data : [view.data];
  const isWaitlist = view.kind === 'store_waitlist' || view.kind === 'store_waitlist_entry';
  return <section className="eatlog-ai-read-card"><strong>{names[view.kind]}</strong>
    {isWaitlist && <small>대기 목록에 표시된 팀만 확인했어요. {view.as_of ? `${displayDate(view.as_of)} 조회 기준. ` : ''}대기시간은 신청부터 현재 또는 호출 시각까지예요. 평균은 제공되지 않아요.</small>}
    {rows.length === 0 && <p>조회 범위에 해당하는 기록이 없어요.</p>}
    {rows.map((row, index) => <div className="eatlog-ai-read-entry" key={String(row.entry_id ?? row.reservation_id ?? row.visit_id ?? row.customer_ref ?? index)}>
      {Object.entries(row).filter(([key]) => key in fieldLabels).map(([key, value]) => <div key={key}><span>{fieldLabels[key]}</span><strong>{value == null ? (key === 'table_label' ? '미배정' : '—') : key.endsWith('_at') || key.startsWith('scheduled_') ? displayDate(value) : key === 'party_size' ? `${value}명` : key === 'wait_minutes' ? `${value}분` : String(value)}</strong></div>)}
    </div>)}
    {(view.more_results || view.source_may_be_truncated) && <small>일부 결과만 표시했습니다. 전체 합계나 평균으로 해석하지 마세요.</small>}
    {view.scope && <small>조회 범위: {view.scope === 'service_date_from_server_yesterday' ? '어제 이후 접수된 웨이팅' : view.scope === 'scheduled_start_from_last_seven_days' ? '최근 7일 이후 예약' : '제한된 조회 목록'}</small>}
    {isWaitlist && <small>호출·재호출·입장 처리는 현재 AI에서 실행할 수 없어요.</small>}
  </section>;
}

export function SuggestionIcon({ category }: { category: string }) {
  const paths: Record<string, React.ReactNode> = {
    '음식점 찾기': <><circle cx="10.5" cy="10.5" r="6.5" /><path d="m15.5 15.5 5 5" /></>,
    '예약': <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M7 3v4m10-4v4M3 10h18m-14 4h4" /></>,
    '웨이팅': <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
    '이용 기록': <><path d="M5 3h14v18l-3-2-4 2-4-2-3 2V3Zm3 5h8m-8 4h8m-8 4h5" /></>,
    '매장 운영': <><path d="M3 9h18l-2-5H5L3 9Zm1 0v11h16V9m-11 11v-7h6v7" /></>,
    '예약·웨이팅': <><rect x="3" y="5" width="17" height="16" rx="2" /><path d="M7 3v4m9-4v4M3 10h17m-9 4v3l2 1" /></>,
    '방문 관리': <><path d="M4 21h16M6 21V3h12v18M10 12h4m-2-2v4m6 0h2" /></>,
    '고객 관리': <><circle cx="9" cy="8" r="3" /><path d="M2 20v-2a7 7 0 0 1 14 0v2m1-15a3 3 0 0 1 0 6m1 3a5 5 0 0 1 4 5v1" /></>,
    '운영 분석': <><path d="M3 21h18M5 17v-5h3v5m3 0V7h3v10m3 0V3h3v14" /></>,
  };
  return <span className="eatlog-ai-example-icon" aria-hidden="true"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{paths[category]}</svg></span>;
}

export function Markdown({ content }: { content: string }) {
  const inline = (value: string) => value.split(/(\*\*[^*\n]+\*\*)/g).map((part, i) => part.startsWith('**') && part.endsWith('**') ? <strong key={i}>{part.slice(2, -2)}</strong> : part);
  const lines = content.split('\n');
  const blocks: React.ReactNode[] = [];
  for (let index = 0; index < lines.length;) {
    if (lines[index].includes('|') && index + 1 < lines.length && /^\s*\|?\s*:?-{3,}/.test(lines[index + 1])) {
      const headers = lines[index].replace(/^\||\|$/g, '').split('|').map(cell => cell.trim());
      const rows: string[][] = [];
      index += 2;
      while (index < lines.length && lines[index].includes('|')) rows.push(lines[index++].replace(/^\||\|$/g, '').split('|').map(cell => cell.trim()));
      blocks.push(<div className="eatlog-ai-table-scroll" key={`table-${index}`}><table><thead><tr>{headers.map((cell, i) => <th key={i}>{inline(cell)}</th>)}</tr></thead><tbody>{rows.map((row, i) => <tr key={i}>{headers.map((_, j) => <td key={j}>{inline(row[j] || '')}</td>)}</tr>)}</tbody></table></div>);
    } else if (/^\s*(?:[-*] |\d+\. )/.test(lines[index])) {
      const ordered = /^\s*\d+\. /.test(lines[index]);
      const items: string[] = [];
      while (index < lines.length && /^\s*(?:[-*] |\d+\. )/.test(lines[index])) items.push(lines[index++].replace(/^\s*(?:[-*] |\d+\. )/, ''));
      const children = items.map((item, i) => <li key={i}>{inline(item)}</li>);
      blocks.push(ordered ? <ol key={index}>{children}</ol> : <ul key={index}>{children}</ul>);
    } else { blocks.push(<React.Fragment key={index}>{inline(lines[index])}{index < lines.length - 1 && <br />}</React.Fragment>); index++; }
  }
  return <>{blocks}</>;
}

export function StoreCardView({ card, onNavigate, onAsk }: { card: StoreCard; onNavigate?: (id: string, page: 'detail' | 'reservation') => void; onAsk: (card: StoreCard) => void }) {
  const image = card.image_url?.startsWith('/customer/') ? `/api${card.image_url}` : null;
  return <article className="eatlog-ai-store-card">
    {image ? <img className="eatlog-ai-store-image" src={image} alt={`${card.name} 매장 사진`} /> : <div className="eatlog-ai-store-image eatlog-ai-store-placeholder" role="img" aria-label="매장 사진 없음">매장 사진 없음</div>}
    <div className="eatlog-ai-store-details"><strong>{card.name}</strong><span>{card.address}</span>{card.menu?.length > 0 && <div className="eatlog-ai-store-menu">{card.menu.slice(0, 3).map((item, i) => <span key={i}>{item.name}{item.price && item.currency ? ` · ${Number(item.price).toLocaleString('ko-KR')} ${item.currency}` : ''}</span>)}</div>}</div>
    <div className="eatlog-ai-store-actions"><button type="button" onClick={() => onNavigate?.(card.id, 'detail')}>상세보기</button><button type="button" onClick={() => onNavigate?.(card.id, 'reservation')}>직접 예약하기</button></div>
    <button type="button" className="eatlog-ai-store-ask" onClick={() => onAsk(card)}><img src="/images/eatlog-ai-avatar.png" alt="" width="17" height="17" /> AI에게 예약 요청하기</button>
  </article>;
}

export function AiNewConversationMenu({ onConfirm, mode = 'customer' }: { onConfirm: () => void; mode?: 'customer' | 'merchant' }) {
  const [open, setOpen] = React.useState(false);
  const [confirm, setConfirm] = React.useState(false);
  const dialog = <div className={`eatlog-ai-dialog-backdrop${mode === 'merchant' ? ' eatlog-ai-merchant-dialog-backdrop' : ''}`} role="presentation"><div className="eatlog-ai-dialog" role="dialog" aria-modal="true" aria-labelledby="eatlog-ai-new-title"><h2 id="eatlog-ai-new-title">새 대화를 시작할까요?</h2><p>{mode === 'merchant' ? <>현재 매장 AI 대화 내역만 초기화됩니다.<br />예약·웨이팅·방문·고객 데이터는 삭제되지 않고 그대로 유지됩니다.</> : '현재 대화가 초기화됩니다. 예약, 웨이팅 및 이용 내역은 그대로 유지됩니다.'}</p><div><button type="button" onClick={() => setConfirm(false)}>취소</button><button type="button" onClick={() => { setConfirm(false); onConfirm(); }}>새 대화 시작</button></div></div></div>;
  return <div className={`eatlog-ai-header-menu eatlog-ai-header-menu-${mode}`}><button type="button" aria-label="AI 대화 메뉴" aria-expanded={open} aria-haspopup="menu" onClick={() => setOpen(value => !value)}><svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="6" cy="12" r="2" /><circle cx="12" cy="12" r="2" /><circle cx="18" cy="12" r="2" /></svg></button>
    {open && <div className="eatlog-ai-menu-popover"><button type="button" onClick={() => { setOpen(false); setConfirm(true); }}><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M4 5h16v12H9l-5 3V5Z" /><path d="M12 8v6M9 11h6" /></svg> 새 대화 시작</button></div>}
    {confirm && (mode === 'merchant' ? createPortal(dialog, document.body) : dialog)}
  </div>;
}

const previewActions: Record<string, { label: string; mode: AiMode; category: string }> = {
  create_reservation: { label: '예약 생성', mode: 'customer', category: '예약' },
  change_reservation: { label: '예약 변경', mode: 'customer', category: '예약' },
  cancel_reservation: { label: '예약 취소', mode: 'customer', category: '예약' },
  submit_waitlist: { label: '웨이팅 신청', mode: 'customer', category: '웨이팅' },
  cancel_waitlist: { label: '웨이팅 취소', mode: 'customer', category: '웨이팅' },
  call_waitlist: { label: '웨이팅 호출', mode: 'merchant', category: '웨이팅' },
  recall_waitlist: { label: '웨이팅 재호출', mode: 'merchant', category: '웨이팅' },
  admit_waitlist: { label: '웨이팅 입장', mode: 'merchant', category: '방문 관리' },
  admit_reservation: { label: '예약 입장', mode: 'merchant', category: '방문 관리' },
};
const previewFields: Record<string, string> = {
  store_name: '매장', customer_name: '예약·신청자', party_size: '인원', scheduled_start: '예약 시각',
  scheduled_end: '종료 예정', service_date: '이용일', queue_number: '대기 번호', table_label: '테이블',
  status: '상태', registered_at: '신청 시각', called_at: '호출 시각', call_expires_at: '호출 만료 시각', call_grace_minutes: '호출 유예시간',
};
const statusLabels: Record<string, string> = { confirmed: '확정', grace_expired: '지각 유예 만료', cancelled: '취소', admitted: '입장', no_show: '노쇼', waiting: '대기 중', called: '호출 중', call_expired: '호출 만료' };
function previewValue(key: string, value: unknown) {
  if (value == null) return key === 'table_label' ? '미배정' : '미정';
  if (key === 'status') return statusLabels[String(value)] ?? '확인 필요';
  if (key === 'party_size') return `${value}명`;
  if (key === 'call_grace_minutes') return `${value}분`;
  if (key.endsWith('_at') || key.startsWith('scheduled_')) return displayDate(value);
  return typeof value === 'string' || typeof value === 'number' ? String(value) : '확인 불가';
}
export function WritePreviewView({ preview, mode }: { preview: AiWritePreview; mode: AiMode }) {
  const action = previewActions[preview.action];
  if (!action || action.mode !== mode || preview.execution_available !== false || preview.confirmation_id !== null || !preview.after || typeof preview.after !== 'object' || Array.isArray(preview.after)) return null;
  const keys = Object.keys(previewFields).filter(key => (mode === 'customer' || key !== 'customer_name') && (Object.prototype.hasOwnProperty.call(preview.after, key) || Object.prototype.hasOwnProperty.call(preview.before ?? {}, key)));
  return <section className="eatlog-ai-read-card eatlog-ai-write-preview" aria-label={`${action.label} 확인 내용`}>
    <strong className="eatlog-ai-card-title"><SuggestionIcon category={action.category} />{action.label} 확인</strong>
    <small>요청 검토용 · 아직 실행되지 않았어요.</small>
    <div className="eatlog-ai-preview-details">{keys.map(key => {
      const previous = preview.before?.[key];
      const next = preview.after?.[key];
      const changed = Boolean(preview.before && Object.prototype.hasOwnProperty.call(preview.before, key) && previous !== next);
      return <div className="eatlog-ai-preview-field" key={key}><span>{previewFields[key]}</span><div>{changed && <small>현재: {previewValue(key, previous)}</small>}<strong>{changed ? '예정: ' : ''}{previewValue(key, next)}</strong></div></div>;
    })}</div>
    <p>확인 당시의 정보이며 좌석·상태는 달라질 수 있어요. 실제 처리는 기존 {mode === 'customer' ? '예약·웨이팅' : '매장 관리'} 화면에서 진행해 주세요.</p>
    <button type="button" disabled className="eatlog-ai-preview-disabled">AI 실행 준비 중</button>
  </section>;
}
