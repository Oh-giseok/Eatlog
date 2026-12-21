import { useState } from 'react';
import { Button, FormControlLabel, Radio, RadioGroup, Stack, TextField, Typography } from '@mui/material';

export type Choice = { label: string; fields: string[] };

export function MerchantChoices({choices, disabled, submit}: {
  choices: Choice[]; disabled: boolean; submit: (message: string) => void;
}) {
  const [selected, select] = useState('');
  const [values, setValues] = useState<Record<string,string>>({});
  const row = choices.find(c => c.label === selected);
  const fields = row?.fields ?? [];
  const ready = !!row && fields.every(f => values[f]?.trim());
  function confirm() {
    if (!row || !ready || disabled) return;
    submit(['업무 선택 · ' + row.label, ...fields.map(f => f + ' · ' + values[f].trim())].join('\n'));
  }
  return <Stack className="eatlog-ai-read-card" spacing={1.5} sx={{p:2}}>
    <RadioGroup aria-label="업무 선택" value={selected} onChange={e => select(e.target.value)}>
      {choices.map(({label}) =>
        <FormControlLabel key={label} value={label} disabled={disabled} control={<Radio size="small"/>} label={label}/>)}
    </RadioGroup>
    {fields.length > 0 && <Typography variant="caption">개인정보와 비밀번호는 입력하지 마세요.</Typography>}
    {fields.map(f => <TextField key={f} label={f} required size="small" disabled={disabled}
      value={values[f] ?? ''} onChange={e => setValues({...values,[f]:e.target.value.slice(0,180)})}/>)}
    <Button variant="contained" disabled={disabled || !ready} onClick={confirm}>선택 완료</Button>
    <Typography variant="body2" color="text.secondary">원하는 업무가 목록에 없으면 아래 채팅창에 바로 입력해 주세요.</Typography>
  </Stack>;
}
