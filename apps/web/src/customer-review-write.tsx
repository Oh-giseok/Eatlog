import React from 'react';
import { Alert, Box, Button, ButtonBase, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Stack, TextField, Typography, useMediaQuery } from '@mui/material';
import { customerColors } from './theme';

// CX02 고객 리뷰 작성. 계약: docs/architecture/customer-feedback-backend-stage-4-6.md
// 1) POST /customer/me/visits/{visit_id}/review-images 로 사진을 하나씩 올려 asset_id를 받고
// 2) POST /customer/me/visits/{visit_id}/review 로 별점·글·영수증 1장·현장 사진 1~8장을 등록한다.
// 영수증은 방문 확인용이며 공개 리뷰 목록에는 나가지 않는다(백엔드가 제외).

export type ReviewMedia = { asset_id: string; kind: 'receipt' | 'visit_photo'; position: number };
// GET /customer/me/reviews 는 본인 리뷰라 영수증까지 포함한 전체 상세를 준다. 등록 직후 응답도 같은 모양이다.
export type WrittenReview = {
  id: string; visit_id: string; rating: number; status: 'published' | 'deleted';
  body?: string; created_at?: string; updated_at?: string; media?: ReviewMedia[];
  store_reply?: { id: string; body: string; created_at: string; updated_at: string } | null;
};
export const reviewImageUrl = (assetId: string, variant: 'thumb' | 'full' = 'thumb') => `/api/review-images/${encodeURIComponent(assetId)}/${variant}`;

const ALLOWED_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const MAX_BYTES = 8 * 1024 * 1024;
const MAX_PHOTOS = 8;
const MAX_BODY = 4000;
const RATING_LABELS = ['', '별로예요', '아쉬워요', '보통이에요', '좋아요', '최고예요'];

const ERROR_MESSAGES: Record<string, string> = {
  VISIT_NOT_FOUND: '리뷰를 쓸 수 있는 방문이 아니에요. 방문 확인이 끝난 기록만 리뷰를 쓸 수 있어요.',
  VISIT_ALREADY_REVIEWED: '이 방문에는 이미 리뷰를 작성했어요.',
  REVIEW_IMAGE_INVALID: '사진 업로드가 만료되었거나 확인되지 않아요. 사진을 다시 올려 주세요.',
  REVIEW_IMAGE_ALREADY_USED: '이미 다른 리뷰에 쓴 사진이에요. 사진을 다시 올려 주세요.',
  REVIEW_DUPLICATE_IMAGE: '같은 사진이 두 번 들어갔어요.',
  REVIEW_BODY_REQUIRED: '리뷰 내용을 입력해 주세요.',
  REVIEW_REQUEST_KEY_CONFLICT: '등록 중 내용이 바뀌었어요. 창을 닫고 다시 작성해 주세요.',
  REVIEW_NOT_FOUND: '리뷰를 찾을 수 없어요. 목록을 새로고침해 주세요.',
  REVIEW_DELETED: '이미 삭제한 리뷰예요.',
  UNSUPPORTED_IMAGE_TYPE: 'JPG, PNG, WebP 사진만 올릴 수 있어요.',
  IMAGE_TOO_LARGE: '사진은 한 장에 8MB까지 올릴 수 있어요.',
  INVALID_IMAGE: '사진 파일을 읽지 못했어요. 다른 사진을 골라 주세요.',
};

async function errorMessage(response: Response, fallback: string) {
  const body = await response.json().catch(() => null) as { detail?: { code?: string } | string } | null;
  const code = typeof body?.detail === 'object' ? body.detail?.code : undefined;
  if (response.status === 401) return '로그인이 필요해요. 다시 로그인해 주세요.';
  return (code && ERROR_MESSAGES[code]) || fallback;
}

// HTTP 헤더는 한글을 그대로 보낼 수 없어서, 영문·숫자 이름이 아니면 일반 이름으로 바꾼다.
function headerSafeName(file: File) {
  const extension = file.type.split('/')[1] || 'jpg';
  return /^[\x20-\x7E]{1,120}$/.test(file.name) ? file.name : `review-image.${extension}`;
}

async function uploadImage(visitId: string, file: File): Promise<string> {
  if (!ALLOWED_TYPES.includes(file.type)) throw new Error(ERROR_MESSAGES.UNSUPPORTED_IMAGE_TYPE);
  if (file.size > MAX_BYTES) throw new Error(ERROR_MESSAGES.IMAGE_TOO_LARGE);
  const response = await fetch(`/api/customer/me/visits/${encodeURIComponent(visitId)}/review-images`, {
    method: 'POST', credentials: 'include', body: file,
    headers: { 'Content-Type': file.type, 'X-File-Name': headerSafeName(file) },
  });
  if (!response.ok) throw new Error(await errorMessage(response, '사진을 올리지 못했어요.'));
  return (await response.json() as { asset_id: string }).asset_id;
}

type Photo = { key: string; previewUrl: string; status: 'uploading' | 'ready' | 'error'; assetId?: string; error?: string };

// 수정 모드에서는 이미 올린 사진을 그대로 다시 보낼 수 있다(서버가 기존 연결을 지운 뒤 다시 붙인다).
const existingPhotos = (media: ReviewMedia[] | undefined, kind: ReviewMedia['kind']): Photo[] =>
  (media ?? []).filter((item) => item.kind === kind).sort((a, b) => a.position - b.position)
    .map((item) => ({ key: item.asset_id, previewUrl: reviewImageUrl(item.asset_id), status: 'ready', assetId: item.asset_id }));

function usePhotoUploads(visitId: string, upload = uploadImage, initial: Photo[] = []) {
  const [photos, setPhotos] = React.useState<Photo[]>(initial);
  const urls = React.useRef<string[]>([]);
  React.useEffect(() => () => urls.current.forEach((url) => URL.revokeObjectURL(url)), []);
  const add = (files: File[]) => files.forEach((file) => {
    const key = crypto.randomUUID();
    const previewUrl = URL.createObjectURL(file);
    urls.current.push(previewUrl);
    setPhotos((current) => [...current, { key, previewUrl, status: 'uploading' }]);
    upload(visitId, file)
      .then((assetId) => setPhotos((current) => current.map((photo) => photo.key === key ? { ...photo, status: 'ready', assetId } : photo)))
      .catch((cause: unknown) => setPhotos((current) => current.map((photo) => photo.key === key ? { ...photo, status: 'error', error: cause instanceof Error ? cause.message : '사진을 올리지 못했어요.' } : photo)));
  });
  const remove = (key: string) => setPhotos((current) => current.filter((photo) => photo.key !== key));
  const reset = () => setPhotos([]);
  return { photos, add, remove, reset };
}

function PhotoPicker({ label, help, photos, max, onAdd, onRemove, disabled }: { label: string; help: string; photos: Photo[]; max: number; onAdd: (files: File[]) => void; onRemove: (key: string) => void; disabled: boolean }) {
  const input = React.useRef<HTMLInputElement>(null);
  const canAdd = photos.length < max && !disabled;
  return <Box>
    <Stack direction="row" alignItems="baseline" justifyContent="space-between">
      <Typography variant="body2" fontWeight={800}>{label}</Typography>
      <Typography variant="caption" color="text.secondary">{photos.length}/{max}</Typography>
    </Stack>
    <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>{help}</Typography>
    <Stack direction="row" gap={1} sx={{ flexWrap: 'wrap' }}>
      {photos.map((photo) => <Box key={photo.key} sx={{ position: 'relative', width: 76, height: 76, borderRadius: '10px', overflow: 'hidden', bgcolor: customerColors.secondaryBackground, border: `1px solid ${photo.status === 'error' ? customerColors.error : customerColors.border}` }}>
        <Box component="img" src={photo.previewUrl} alt="" sx={{ width: '100%', height: '100%', objectFit: 'cover', opacity: photo.status === 'ready' ? 1 : .45 }} />
        {photo.status === 'uploading' && <Box role="status" aria-label="사진 올리는 중" sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center' }}><CircularProgress size={20} /></Box>}
        {photo.status === 'error' && <Typography variant="caption" sx={{ position: 'absolute', inset: 'auto 0 0 0', px: .5, py: .25, bgcolor: customerColors.errorBackground, color: customerColors.error, fontSize: 10, lineHeight: 1.3 }}>실패</Typography>}
        <IconButton size="small" aria-label="사진 빼기" disabled={disabled} onClick={() => onRemove(photo.key)} sx={{ position: 'absolute', top: 2, right: 2, width: 22, height: 22, bgcolor: 'rgba(16,24,32,.6)', color: '#fff', fontSize: 14, '&:hover': { bgcolor: 'rgba(16,24,32,.8)' } }}>×</IconButton>
      </Box>)}
      {canAdd && <ButtonBase onClick={() => input.current?.click()} aria-label={`${label} 추가`} sx={{ width: 76, height: 76, borderRadius: '10px', border: `1px dashed ${customerColors.border}`, color: customerColors.secondaryText, display: 'grid', placeItems: 'center', fontSize: 26 }}>+</ButtonBase>}
    </Stack>
    {photos.filter((photo) => photo.error).map((photo) => <Typography key={photo.key} variant="caption" color="error" display="block" sx={{ mt: .5 }}>{photo.error}</Typography>)}
    <input ref={input} type="file" hidden accept={ALLOWED_TYPES.join(',')} multiple={max > 1}
      onChange={(event) => { const files = Array.from(event.target.files ?? []).slice(0, max - photos.length); event.target.value = ''; if (files.length) onAdd(files); }} />
  </Box>;
}

export type ReviewEvidence = {
  rating: number;
  body: string;
  receipt_asset_id: string;
  photo_asset_ids: string[];
};

type ReviewDialogProps = {
  visit: { id: string; store_name: string; visited_at: string };
  initialRating?: number;
  initialBody?: string;
  /** 있으면 수정 모드: PUT /customer/me/reviews/{id} 로 저장하고 onCreated로 수정된 리뷰를 돌려준다. */
  existing?: WrittenReview;
  onClose: () => void;
  upload?: typeof uploadImage;
} & (
  | { onCreated: (review: WrittenReview) => void; onPrepare?: never }
  | { onPrepare: (data: ReviewEvidence) => void; onCreated?: never }
);

export function CustomerReviewWriteDialog({ visit, initialRating = 0, initialBody, existing, onClose, onCreated, onPrepare, upload }: ReviewDialogProps) {
  const fullScreen = useMediaQuery('(max-width:600px)');
  const editing = Boolean(existing);
  const requestKey = React.useRef(crypto.randomUUID());
  const [rating, setRating] = React.useState(existing?.rating ?? initialRating);
  const [body, setBody] = React.useState(existing?.body ?? initialBody ?? '');
  const receipt = usePhotoUploads(visit.id, upload, existingPhotos(existing?.media, 'receipt'));
  const visitPhotos = usePhotoUploads(visit.id, upload, existingPhotos(existing?.media, 'visit_photo'));
  const [submitting, setSubmitting] = React.useState(false);
  const [error, setError] = React.useState('');

  const receiptReady = receipt.photos.length === 1 && receipt.photos[0].status === 'ready';
  const readyPhotos = visitPhotos.photos.filter((photo) => photo.status === 'ready');
  const uploading = [...receipt.photos, ...visitPhotos.photos].some((photo) => photo.status === 'uploading');
  const hasFailed = [...receipt.photos, ...visitPhotos.photos].some((photo) => photo.status === 'error');
  const missing = [
    rating === 0 && '별점',
    !body.trim() && '리뷰 내용',
    !receiptReady && '영수증 사진',
    readyPhotos.length === 0 && '현장 사진',
  ].filter(Boolean) as string[];
  const dirty = editing
    ? rating !== existing?.rating || body !== (existing?.body ?? '') || receipt.photos.some((photo) => photo.key !== photo.assetId) || visitPhotos.photos.map((photo) => photo.assetId).join() !== existingPhotos(existing?.media, 'visit_photo').map((photo) => photo.assetId).join()
    : rating > 0 || body.trim() !== '' || receipt.photos.length > 0 || visitPhotos.photos.length > 0;
  const canSubmit = missing.length === 0 && !uploading && !hasFailed && !submitting && (!editing || dirty);

  const submit = async () => {
    if (!canSubmit) return;
    if (onPrepare) {
      onPrepare({rating,body:body.trim(),receipt_asset_id:receipt.photos[0].assetId!,photo_asset_ids:readyPhotos.map(photo=>photo.assetId!)});
      return;
    }
    setSubmitting(true); setError('');
    try {
      const path = existing ? `/api/customer/me/reviews/${encodeURIComponent(existing.id)}` : `/api/customer/me/visits/${encodeURIComponent(visit.id)}/review`;
      const response = await fetch(path, {
        method: existing ? 'PUT' : 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ request_key: requestKey.current, rating, body: body.trim(), receipt_asset_id: receipt.photos[0].assetId, photo_asset_ids: readyPhotos.map((photo) => photo.assetId) }),
      });
      if (!response.ok) throw new Error(await errorMessage(response, existing ? '리뷰를 수정하지 못했어요. 잠시 후 다시 시도해 주세요.' : '리뷰를 등록하지 못했어요. 잠시 후 다시 시도해 주세요.'));
      onCreated(await response.json() as WrittenReview);
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : existing ? '리뷰를 수정하지 못했어요.' : '리뷰를 등록하지 못했어요.');
    } finally {
      setSubmitting(false);
    }
  };

  return <Dialog open fullScreen={fullScreen} fullWidth maxWidth="xs" scroll="paper" aria-labelledby="review-write-title"
    onClose={(_event, reason) => { if (submitting || (reason === 'backdropClick' && dirty)) return; onClose(); }}>
    <DialogTitle id="review-write-title" sx={{ pb: .5 }}>
      <Typography component="span" display="block" fontWeight={800} fontSize={18}>{editing ? '리뷰 수정' : '리뷰 작성'}</Typography>
      <Typography component="span" display="block" variant="caption" color="text.secondary">{visit.store_name} · {new Date(visit.visited_at).toLocaleString('ko-KR')} 방문</Typography>
    </DialogTitle>
    <DialogContent dividers sx={{ display: 'grid', gap: 3, borderColor: customerColors.border }}>
      <Box>
        <Typography variant="body2" fontWeight={800} id="review-rating-label">별점</Typography>
        <Stack direction="row" alignItems="center" gap={.25} role="radiogroup" aria-labelledby="review-rating-label" sx={{ mt: .5 }}>
          {[1, 2, 3, 4, 5].map((value) => <IconButton key={value} role="radio" aria-checked={rating === value} aria-label={`${value}점 ${RATING_LABELS[value]}`} disabled={submitting} onClick={() => setRating(value)}
            sx={{ width: 40, height: 40, fontSize: 30, lineHeight: 1, color: value <= rating ? '#F5B400' : customerColors.border }}>★</IconButton>)}
          <Typography variant="body2" color="text.secondary" sx={{ ml: 1 }}>{RATING_LABELS[rating]}</Typography>
        </Stack>
      </Box>
      <TextField label="리뷰 내용" placeholder="음식, 서비스, 분위기는 어땠나요?" multiline minRows={4} value={body} disabled={submitting}
        onChange={(event) => setBody(event.target.value.slice(0, MAX_BODY))}
        helperText={`${body.length.toLocaleString('ko-KR')}/${MAX_BODY.toLocaleString('ko-KR')}자`} />
      <PhotoPicker label="영수증 사진" help="방문 확인에만 쓰이고 다른 사람에게 공개되지 않아요." photos={receipt.photos} max={1} onAdd={receipt.add} onRemove={receipt.remove} disabled={submitting} />
      <PhotoPicker label="현장 사진" help="음식이나 매장 사진을 1장 이상 올려 주세요. 리뷰와 함께 공개돼요." photos={visitPhotos.photos} max={MAX_PHOTOS} onAdd={visitPhotos.add} onRemove={visitPhotos.remove} disabled={submitting} />
      {error && <Alert severity="error" sx={{ borderRadius: 2 }}>{error}</Alert>}
    </DialogContent>
    <DialogActions sx={{ px: 3, py: 1.5, gap: 1, flexDirection: 'column', alignItems: 'stretch' }}>
      {!canSubmit && !submitting && <Typography variant="caption" color="text.secondary" textAlign="center">
        {uploading ? '사진을 올리는 중이에요.' : hasFailed ? '올리지 못한 사진을 빼고 다시 골라 주세요.' : missing.length ? `${missing.join(', ')}을(를) 입력해 주세요.` : '바뀐 내용이 없어요.'}
      </Typography>}
      <Stack direction="row" gap={1}>
        <Button fullWidth variant="outlined" onClick={onClose} disabled={submitting} sx={{ minHeight: 46, borderRadius: 2, color: customerColors.navy, borderColor: customerColors.border }}>{onPrepare ? '취소하기' : '닫기'}</Button>
        <Button fullWidth variant="contained" onClick={() => void submit()} disabled={!canSubmit} sx={{ minHeight: 46, borderRadius: 2, bgcolor: customerColors.navy, '&:hover': { bgcolor: customerColors.navyPressed } }}>
          {submitting ? <CircularProgress size={20} color="inherit" /> : onPrepare ? '작성 내용 확인' : editing ? '수정 완료' : '리뷰 등록'}
        </Button>
      </Stack>
    </DialogActions>
  </Dialog>;
}
