import * as React from 'react';
import { Alert, Box, Button, Card, Dialog, SvgIcon, Stack, Typography } from '@mui/material';
import { bookingRequest } from './crm-booking-data';

import type { ReportLookup } from "./ai-chat-client";

type FileRow = { record_id?:string; report_id: string; report_created_at?:string; conversation_title?:string; format: 'pdf' | 'docx' | 'json'; filename: string; created_at: string };
type Report = {
  report_title: string; store_name: string; summary: string;
  analysis_sections: { heading: string; body: string }[];
  metrics: { name: string; value: string | number; unit: string; period_role?: string }[];
  key_metric_indices?: number[];
  strategies: { title?:string; suggested_time?:string; priority: string; action: string; rationale: string; expected_effect: string; indicator: string }[];
  sources: { title: string; url: string }[]; limitations: string[];
};


const formats = {
  pdf: { name: 'PDF', color: '#ac3434', tint: '#fff0ee' },
  docx: { name: 'Word', color: '#245ca1', tint: '#edf4ff' },
  json: { name: 'JSON', color: '#247149', tint: '#eaf6ee' },
};

const paths = {
  file: 'M5 3h9l5 5v13H5z M14 3v6h5 M8 13h8 M8 17h6',
  open: 'M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0z',
  download: 'M12 3v12m-5-5 5 5 5-5 M4 16v5h16v-5',
  expand: 'M9 3H3v6m12-6h6v6M3 15v6h6m6 0h6v-6',
  close: 'm6 6 12 12M18 6 6 18',
};
function ArtifactIcon({ name }: { name: keyof typeof paths }) {
  return <SvgIcon fontSize="small" aria-hidden="true"><path d={paths[name]} fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"/></SvgIcon>;
}

function WordPreview({ report }: { report: Report }) {
  const featured = report.key_metric_indices?.map(i => report.metrics[i]).filter(Boolean) ?? [];
  return <Box component="article" sx={{ maxWidth: 720, mx: 'auto', p: { xs: 1, sm: 3 }, overflowWrap: 'anywhere' }}>
    <Typography variant="overline">{report.store_name}</Typography>
    <Typography component="h2" variant="h5">{report.report_title}</Typography><p>{report.summary}</p>
    {featured.length>0 && <Box sx={{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(130px,1fr))",gap:1}}>
      {featured.map((m,i)=><Box key={i} sx={{bgcolor:"#eff4f8",p:1.5,borderRadius:1}}>{m.name}
        <Typography fontWeight={700}>{Number(m.value).toLocaleString("ko-KR")}{m.unit==="KRW"?"원":m.unit}</Typography></Box>)}
    </Box>}
    {report.analysis_sections.filter(s=>!report.summary.includes(s.body)).map((section,i) => <section key={i}><h3>{section.heading}</h3><p>{section.body}</p></section>)}
    {report.strategies.map((s,i) => <Box key={i} sx={{bgcolor:"#eff4f8",my:1,p:1.5,borderRadius:1}}>
      <Typography fontWeight={700}>{[s.priority,s.title,s.suggested_time].filter(Boolean).join(" · ")}</Typography>
      {s.action}<Typography color="text.secondary">{s.expected_effect}</Typography>
      {s.rationale && <Typography variant="body2">{s.rationale}</Typography>}
      {s.indicator && <small>확인 지표 · {s.indicator}</small>}</Box>)}
    {report.metrics.length > 0 && <details><summary>전체 지표</summary><ul>{report.metrics.map((m,i) =>
      <li key={i}>{m.name} · {m.value}{m.unit==="KRW"?"원":m.unit}</li>)}</ul></details>}
    {report.limitations.length > 0 && <><h3>분석 한계</h3><ul>{report.limitations.map((s,i)=><li key={i}>{s}</li>)}</ul></>}
    {report.sources.length > 0 && <><h3>참고 자료</h3>{report.sources.map((s,i)=><p key={i}>{s.title} · {s.url}</p>)}</>}
  </Box>;
}

function Preview({ file, url, close }: { file: FileRow; url: string; close: () => void }) {
  const [expanded, setExpanded] = React.useState(false);
  const [result,setResult] = React.useState<{ pdf?: string; text?: string; report?: Report; error?: boolean }>({});
  React.useEffect(() => {
    const controller = new AbortController();
    let objectUrl: string | undefined;
    async function load() {
      const response = await fetch(url + '?preview=true', { credentials: 'include', signal: controller.signal });
      if (!response.ok) throw new Error();
      if (file.format === 'pdf') {
        const blob = await response.blob();
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        setResult({pdf: objectUrl});
      } else {
        const parsed = await response.json();
        if (!controller.signal.aborted) setResult(file.format === 'docx' ? {report: parsed} : {text: JSON.stringify(parsed,null,2)});
      }
    }
    load().catch(() => { if (!controller.signal.aborted) setResult({error:true}); });
    return () => { controller.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [url,file.format]);
  const heading = formats[file.format].name + ' 미리보기';
  const toolbar = <Stack spacing={1} sx={{ flexShrink: 0, p: 1.5, bgcolor: '#f4f7fa', borderBottom: '1px solid #dce3ea' }}>
    <Typography component="h3" variant="subtitle2" fontWeight={750}>{heading}</Typography>
    <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{file.filename}</Typography>
    <Stack direction="row" useFlexGap flexWrap="wrap" spacing={1}>
      <Button size="small" component="a" href={url} download startIcon={<ArtifactIcon name="download"/>}>원본 다운로드</Button>
      <Button size="small" startIcon={<ArtifactIcon name="expand"/>} onClick={() => setExpanded(!expanded)}>{expanded ? '기본 크기' : '전체 화면'}</Button>
      <Button size="small" startIcon={<ArtifactIcon name="close"/>} onClick={close}>닫기</Button>
    </Stack>
  </Stack>;
  const body = <Box tabIndex={0} aria-label={heading + ' 내용'} sx={{ flex: 1, minHeight: 0, overflow: result.pdf ? 'hidden' : 'auto', overscrollBehavior: 'contain', bgcolor: 'white' }}>
    {result.error ? <Alert severity="error">파일을 열 수 없습니다.</Alert>
      : result.pdf ? <iframe title="저장된 PDF" src={result.pdf} style={{display:'block',width:'100%',height:'100%',border:0}}/>
      : result.text ? <Box component="pre" sx={{ m: 0, p: 2, fontFamily: 'monospace', fontSize: 13, lineHeight: 1.65,
        color: '#193750', bgcolor: '#f8fafc', whiteSpace:'pre-wrap', overflowWrap:'anywhere' }}>{result.text}</Box>
      : result.report ? <WordPreview report={result.report}/> : <Typography sx={{p:2}}>파일을 불러오는 중입니다.</Typography>}
  </Box>;
  return <Dialog open onClose={close} maxWidth={false} fullScreen={expanded}
    slotProps={{ paper: { 'aria-label': heading, sx: {
      m: 0, overflow: 'hidden', maxWidth: 'none', maxHeight: 'none',
      width: expanded ? '100%' : { xs: 'calc(100% - 8px)', sm: 'calc(100% - 24px)', lg: '90vw' },
      height: expanded ? '100dvh' : { xs: 'calc(100dvh - 8px)', sm: 'calc(100dvh - 24px)', lg: '90dvh' },
    } } }}>
    {toolbar}
    {body}
  </Dialog>;
}

export function ReportFormatChoice({disabled,save}:{disabled:boolean;save:(format:string)=>void}) {
  const [selected,setSelected] = React.useState('');
  return <Card variant="outlined" sx={{p:1.5}}><Stack spacing={1}>
    <Typography fontWeight={700}>보고서 파일 형식 선택</Typography>
    {Object.entries(formats).map(([key,{name,color}]) => <Button key={key} disabled={disabled} aria-pressed={selected===key}
      variant={selected===key?'contained':'outlined'} onClick={()=>setSelected(key)}
      startIcon={<Box sx={{color:selected===key?'white':color}}><ArtifactIcon name="file"/></Box>}>
      {name} · {{pdf:'열람 및 공유용 보고서',docx:'편집 가능한 보고서',json:'구조화된 분석 데이터'}[key]}</Button>)}
    <Button disabled={!selected || disabled} variant="contained" onClick={()=>save(selected)}>저장</Button>
    <Typography variant="caption">저장된 보고서는 분석 리포트의 분석 산출물에서 확인하실 수 있습니다.</Typography>
  </Stack></Card>;
}

type FileRef = {report_id:string;format:string;formats?:readonly string[]};
export function ReportArtifacts({storeId, recordId, only, lookup, highlight, onDismissHighlight}: {
  storeId:string;recordId:string;only?:FileRef;lookup?:ReportLookup;highlight?:FileRef;
  onDismissHighlight?: () => void;
}) {
  const targetCard = React.useRef<HTMLDivElement>(null);
  const [files,setFiles] = React.useState<FileRow[] | null>(null);
  const [error,setError] = React.useState(false);
  const [opened,setOpened] = React.useState<FileRow | null>(null);
  const [revision,refresh] = React.useReducer(n => n + 1,0);
  const root = '/stores/'+encodeURIComponent(storeId)+'/crm/ai-conversations';
  const recordPath = (id:string) => root+'/records/'+encodeURIComponent(id)+'/artifacts';
  const params = new URLSearchParams({current:recordId});
  if (lookup?.format) params.set('fmt',lookup.format);
  if (lookup?.query) params.set('q',lookup.query);
  if (lookup?.day) params.set('day',lookup.day);
  if (lookup?.current_only) params.set('local_only','true');
  const receipt = only?.report_id ?? lookup?.match_report;
  const path = receipt ? recordPath(recordId)+'?report_id='+encodeURIComponent(receipt)
    : lookup ? root+'/artifacts?'+params : recordPath(recordId);
  React.useEffect(() => {
    const controller = new AbortController();
    setError(false); setFiles(null); setOpened(null);
    bookingRequest<FileRow[]>(path,{signal:controller.signal}).then(rows => {
      if (!controller.signal.aborted) setFiles(only ? rows.filter(row => row.report_id === only.report_id && (only.formats ?? [only.format]).includes(row.format)) : lookup?.match_report ? rows.filter(row => row.report_id === lookup.match_report) : rows);
    }).catch(() => { if (!controller.signal.aborted) { setError(true); setOpened(null); } });
    return () => controller.abort();
  },[path,revision,only?.report_id,only?.format,only?.formats,lookup?.match_report]);
  React.useEffect(() => {
    const saved = (e: Event) => { if (lookup || (e as CustomEvent).detail === recordId) refresh(); };
    window.addEventListener('eatlog:report-saved',saved);
    return () => window.removeEventListener('eatlog:report-saved',saved);
  },[recordId,lookup]);
  React.useEffect(() => {
    if (files && highlight) targetCard.current?.scrollIntoView({block:"nearest"});
  },[files,highlight?.report_id,highlight?.format]);
  React.useEffect(() => {
    if (!highlight || !onDismissHighlight) return;
    const outside = (event: Event) => {
      if (!targetCard.current || !event.composedPath().includes(targetCard.current)) onDismissHighlight();
    };
    document.addEventListener("click", outside, true);
    return () => document.removeEventListener("click", outside, true);
  },[highlight,onDismissHighlight]);
  const url = (f: FileRow) => '/api'+recordPath(f.record_id ?? recordId)+'/'+encodeURIComponent(f.report_id)+'/'+f.format;
  return <Stack spacing={1.25} aria-label="저장된 분석 산출물" sx={{minHeight:0,minWidth:0,overflowY:"auto",pr:.5,pb:.5,"& > *":{flexShrink:0}}}>
    {error ? <Alert severity="warning">산출물 목록을 확인할 수 없습니다. <Button onClick={refresh}>다시 시도</Button></Alert>
      : files === null ? <Typography>목록을 불러오는 중입니다.</Typography>
      : !files.length ? <Typography color="text.secondary">{lookup ? "조건에 맞는 저장된 보고서가 없습니다." : "이 대화에 저장된 산출물이 없습니다"}</Typography>
      : files.map(file => {
        const {name, color, tint} = formats[file.format];
        const selected = (opened ?? highlight)?.report_id === file.report_id && (opened ?? highlight)?.format === file.format;
        const target = new URLSearchParams({mode:'crm',store_id:storeId,crm_menu:'reports',record_id:file.record_id ?? recordId,report_id:file.report_id,format:file.format});
        return <React.Fragment key={url(file)}>
          <Card data-report-id={file.report_id} data-report-format={file.format}
          ref={highlight?.report_id===file.report_id && highlight.format===file.format ? targetCard : undefined} variant="outlined" sx={{ flexShrink: 0, borderRadius: 2, p: 1.5,
          borderColor: selected ? '#315573' : '#d9e1e8', bgcolor: selected ? '#f2f6fa' : 'white',
          ...(!only && !lookup && {display:'grid',gridTemplateColumns:'minmax(0, 1fr) auto',
            alignItems:'center',gap:1.5,containerType:'inline-size'}) }}>
          <Stack direction="row" spacing={1.5} alignItems="flex-start" sx={{minWidth:0}}>
            <Box sx={{display:'grid',placeItems:'center',width:38,height:42,flexShrink:0,color,bgcolor:tint,borderRadius:1.5}}>
              <ArtifactIcon name="file"/>
            </Box>
            <Box sx={{minWidth:0}}>
              {only && <Typography variant="caption">보고서 저장 완료</Typography>}
              {lookup && file.conversation_title && <Typography variant="caption">{file.conversation_title}</Typography>}
              <Typography variant="subtitle2" fontWeight={700} sx={{overflowWrap:'anywhere',color:'#10283e'}}>{file.filename}</Typography>
              <Typography variant="caption" color="text.secondary">{name} · <time dateTime={file.created_at}>{new Date(file.created_at).toLocaleString('ko-KR')}</time></Typography>
            </Box>
          </Stack>
          <Stack direction="row" useFlexGap spacing={1} sx={only || lookup ? {mt:1.25} : {
            whiteSpace:'nowrap', '@container (max-width: 420px)': {flexDirection:'column'}
          }}>
            {!only && !lookup && <Button size="small" variant={selected ? 'contained' : 'outlined'} aria-pressed={selected}
              startIcon={<ArtifactIcon name="open"/>} onClick={()=>{onDismissHighlight?.();setOpened(file);}}>열기</Button>}
            {(only || lookup) && <Button fullWidth variant="contained" sx={{bgcolor:'#10283e'}} component="a" href={'/?'+target}>분석 산출물로 이동</Button>}
            {!only && !lookup && <Button size="small" variant="outlined" component="a" href={url(file)} download startIcon={<ArtifactIcon name="download"/>}>다운로드</Button>}
          </Stack>
        </Card></React.Fragment>;
      })}
    {opened && <Preview key={url(opened)} file={opened} url={url(opened)} close={()=>setOpened(null)}/>}
  </Stack>;
}
