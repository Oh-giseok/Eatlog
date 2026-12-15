type Point = {units:string;revenue:string;revenue_delta:string;revenue_change_pct:string|null;contribution:string|null};
type Option = {
  scope?:string;
  action:string;benefit_hypothesis:string;measure:string;stop_condition:string;cost_or_risk:string;
  coupon_amount?:number;coupon_minimum?:number;blocked?:string;opportunity_cost?:string;
  recovery?:{periods_to_recover?:string;needed_cash_per_period?:string;roi_pct?:string};comparison_period?:string;
  incremental_units_to_cover_cost?:string;
};
type Decision = {
  registered_price?:string;
  item_scope?:{units:string;orders:number|null;period?:{start_date:string;end_date:string}};
  catalog_reference?:{product:string;match:'same_spec'|'same_name'|'similar_name';stores:number;test_stores:number;
    low:number;high:number;mean:number;median:number;own_to_median:number};
  selected_index?:number|null;
  market_sample?:{area:string;mean:number;median:number;low:number;high:number;own?:string;
    difference?:number;difference_pct?:number;rows:{month:string;unit:string;seller:string;price:number;reference?:number}[]};
  discount_test?:{percent:string;required_multiple:string|null;basis:string};
  reference_stress?:{baseline_units:string;minimum_units:string;basis:string};
  menu?:string;scenario?:{scenarios:Point[];required_units:string|null;cost_assumption?:string};
  price_change?:{effective_price:string;price_change_pct:string|null};
  options:Option[];recommendation?:string;reason:string;basis:string;
  scope?:{dimension?:string;buckets?:number[]};period?:{start_date:string;end_date:string};
};

function amount(value:string|number|null|undefined,unit:string) {
  if (value==null) return '미확인';
  // Group the exact Decimal string without rounding monetary values through Number.
  const [whole,fraction]=String(value).split('.');
  const tail=fraction?.replace(/0+$/,'');
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g,',')+(tail?'.'+tail:'')+unit;
}
export function DecisionCard({report,answer}:{report:Record<string,unknown>;answer?:string}) {
  const data=report as unknown as Decision;
  const {scenario,price_change,options,period,scope}=data;
  const price=price_change?.price_change_pct!=null && Number(price_change.price_change_pct)===0 && !scenario?.scenarios.some(p=>p.contribution!=null)
    ? undefined : price_change;
  if (!Array.isArray(options)) return null;
  const margin=scenario?.scenarios.some(p=>p.contribution!=null);
  const buckets=scope?.buckets?.map(v=>scope.dimension==='hour'?v+'시':'월화수목금토일'[v-1]).join('·');
  const sample=data.market_sample;
  const catalog=data.catalog_reference;
  const item=data.item_scope;
  const selected=options.findIndex((o,i)=>!o.blocked && (data.selected_index==null ? o.action===data.recommendation : data.selected_index===i+1));
  const order=options.map((_,i)=>i).sort((a,b)=>Number(b===selected)-Number(a===selected));
  return <>
  {(catalog || item) && <section className="eatlog-ai-read-card eatlog-ai-options eatlog-ai-summary">
    <strong>{data.menu || '메뉴'} · 판단 근거</strong>
    {item && <div className="eatlog-ai-figures">
      {data.registered_price!=null && <div>등록가<b>{amount(data.registered_price,'원')}</b></div>}
      <div>판매 수량<b>{amount(item.units,'개')}</b></div>
      <div>메뉴 주문<b>{amount(item.orders,'건')}</b></div>
    </div>}
    {item && <small>{item.period && item.period.start_date+' ~ '+item.period.end_date+' · '}POS 기준 · 환불 미반영</small>}
    {catalog && <>
      <div className="eatlog-ai-benchmark">
        <b>{amount(catalog.own_to_median,'배')}</b>
        <div>우리 등록가 / 표본 중앙값<br/>중앙값 {amount(catalog.median,'원')} · {catalog.stores}곳</div>
      </div>
      <small>{catalog.test_stores>0 && <b>테스트 매장 {catalog.test_stores}곳 포함 · 가상 비교 자료<br/></b>}
        {catalog.product} · {catalog.match==='same_spec'?'등록 설명과 단위 일치':catalog.match==='same_name'?'같은 이름':'유사한 이름'} · 지역 시세 아님</small>
      {data.reference_stress && <div>중앙값에 팔 경우 매출 유지에 <b>{amount(data.reference_stress.minimum_units,'개')}</b> 필요
        <small> (기존 {amount(data.reference_stress.baseline_units,'개')}, 동일 구성 가정)</small></div>}
      <details><summary>표본 범위와 계산 기준</summary>
        <div>등록가 {amount(catalog.low,'원')} ~ {amount(catalog.high,'원')} · 평균 {amount(catalog.mean,'원')}</div>
        {data.reference_stress && <div>{data.reference_stress.basis}</div>}
        <div>실제 제공 구성과 결제 가격은 확인되지 않았습니다.</div>
      </details>
    </>}
  </section>}
  <section className="eatlog-ai-read-card eatlog-ai-options">
    <strong>{price?data.menu+' · 가격별 가정':'대안 비교'}</strong>
    {data.discount_test && <>
      <strong>{amount(data.discount_test.percent,'%')} 할인 시 {data.discount_test.required_multiple
        ? '매출 유지에 기존 판매량의 약 '+Number(data.discount_test.required_multiple).toLocaleString('ko-KR',{maximumFractionDigits:3})+'배 필요'
        : '판매량 증가만으로 기존 양의 매출 유지 불가'}</strong>
      <small>{data.discount_test.basis}</small>
    </>}
    {data.selected_index===0 && <small>아래 대안은 검토용이며 선택된 추천안은 없습니다.</small>}
    {price && <>
      <small>{period && period.start_date+' ~ '+period.end_date} {buckets}</small>
      <strong>실효가 {amount(price.effective_price,'원')} · {amount(price.price_change_pct,'%')}</strong>
      {scenario && <><small>등록가 기준 매출 유지 최소 {amount(scenario.required_units,'개')}</small>
        <details><summary>판매량별 매출 시뮬레이션 보기</summary>
        <div className="eatlog-ai-sensitivity" tabIndex={0} role="region" aria-label="가정 판매량별 매출 비교">
          <table><thead><tr><th>수량</th><th>가정 매출</th><th>증감액 · 증감률</th>{margin && <th>공헌이익</th>}</tr></thead>
            <tbody>{scenario.scenarios.map(p=><tr key={p.units} className={p.units===scenario.required_units?'floor':''}>
              <td>{amount(p.units,'개')}</td><td>{amount(p.revenue,'원')}</td><td>{amount(p.revenue_delta,'원')}<br/>{amount(p.revenue_change_pct,'%')}</td>
              {margin && <td>{amount(p.contribution,'원')}</td>}
            </tr>)}</tbody>
          </table>
        </div>
        {!margin && <small>단위 변동비 확인 전에는 공헌이익을 계산할 수 없습니다.</small>}
        {scenario.cost_assumption && <small>{scenario.cost_assumption}</small>}
        </details>
      </>}
      <small>{data.basis}</small>
    </>}
    {order.map(i=>{
      const o=options[i];
      return <details className={'eatlog-ai-option'+(selected===i?' chosen':'')} key={i} open={selected===i}>
      <summary><span><b>{i+1}안</b>{o.action}{selected===i && (o.scope==='pilot'?' · 조건부 시험':' · 추천')}</span></summary>
      <div><b>기대 효과</b>{o.benefit_hypothesis}</div>
      <div><b>비용과 위험</b>{o.cost_or_risk}</div>
      {o.opportunity_cost && <div><b>포기하는 기회</b>{o.opportunity_cost}</div>}
      {o.coupon_amount && <div>제안 할인액 {amount(o.coupon_amount,'원')} · 최소 결제 {amount(o.coupon_minimum,'원')}</div>}
      {o.recovery && <div>{o.comparison_period} 기준 회수 기간 {amount(o.recovery.periods_to_recover,'기간')} · 기간당 필요 순유입 {amount(o.recovery.needed_cash_per_period,'원')} · 투자수익률 {amount(o.recovery.roi_pct,'%')}</div>}
      {o.incremental_units_to_cover_cost && <div>추가 비용 회수 · {amount(o.incremental_units_to_cover_cost,'단위')}</div>}
      <div><b>확인할 지표</b>{o.measure}</div><div><b>중단 기준</b>{o.stop_condition}</div>
      {o.blocked && <strong>{o.blocked}</strong>}
    </details>})}
    {data.reason && !answer?.includes(data.reason) && <small>{data.reason}</small>}
  </section>
  {sample?.rows?.length ? <section className="eatlog-ai-read-card eatlog-ai-options">
    <strong>{data.menu} · {sample.area} 공개 가격 비교</strong>
    <small>{sample.rows[0].month} · {sample.rows[0].unit} 기준 · {sample.rows.length}곳 표본</small>
    {sample.rows.map(r=><div key={r.seller}>{r.seller} {r.reference && '['+r.reference+']'} · {amount(r.price,'원')}</div>)}
    <strong>중앙값 {amount(sample.median,'원')} · 평균 {amount(sample.mean,'원')}</strong>
    <span>범위 {amount(sample.low,'원')} ~ {amount(sample.high,'원')}</span>
    {sample.own!=null ? <span>등록가 {amount(sample.own,'원')} · 중앙값 대비 {amount(sample.difference,'원')} ({amount(sample.difference_pct,'%')})</span>
      : <small>자사 판매 단위나 구성 확인 전에는 가격 차이를 계산하지 않습니다.</small>}
    <small>공개 자료에서 확인한 표본입니다. 지역 전체 시세와 실제 거리는 확인되지 않았습니다.</small>
  </section> : null}</>;
}
