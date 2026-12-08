import { ButtonBase } from '@mui/material';

export function CustomerBrand({ onClick }: { onClick: () => void }) {
  return <ButtonBase type="button" aria-label="EatLog 홈으로 이동" onClick={onClick} sx={{ flexShrink: 0, borderRadius: 0.5, '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.main', outlineOffset: 3 } }}>
    <img src="/images/eatlog-logo.png" alt="" style={{ display: 'block', width: 'clamp(84px, 28vw, 112px)', maxHeight: 40, objectFit: 'contain' }} />
  </ButtonBase>;
}
