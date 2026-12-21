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
    low:number;high:number;mean:number;median:number;own_to_mean?:number;own_to_median:number};
  selected_index?:number|null;
  price_grades?:{product:string;area:string;checked:string;a:number;b:number;c:number;d:number;
    samples:{unit:string;mean:number;median:number;low:number;high:number;rows:{url:string;price:number}[]}[]};
  market_sample?:{area:string;mean:number;median:number;low:number;high:number;own?:string;
    difference?:number;difference_pct?:number;rows:{month:string;unit:string;seller:string;price:number;reference?:number}[]};
  discount_test?:{percent:string;required_multiple:string|null;basis:string};
  reference_stress?:{baseline_units:string;minimum_units:string;basis:string};
  sales_goal?:{target:string;difference:string;percent:string;period:{start_date:string;end_date:string};
    menu_name?:string;required_units?:number;additional_units?:number;baseline_units?:number};
  growth_goal?:{target:string;difference:string;percent:string;period:{start_date:string;end_date:string};
    execution?:{calendar_days:number;daily_gap_krw:number;paid_orders?:number;
      extra_krw_per_order_if_count_fixed?:number;extra_orders_if_net_per_order_fixed?:number;
      combined_case?:{extra_orders:number;extra_krw_per_order:number}}};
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
  const grades=data.price_grades;
  const catalog=data.catalog_reference;
  const average=catalog?.own_to_mean!=null;
  const basis=average?'평균 가격':'중앙값';
  const item=data.item_scope;
  const sales=item && <>
    {catalog && <strong>우리 매장 판매 현황</strong>}
    <div className="eatlog-ai-figures">
      {!catalog && data.registered_price!=null && <div>등록가<b>{amount(data.registered_price,'원')}</b></div>}
      <div>판매 수량<b>{amount(item.units,'개')}</b></div>
      <div>메뉴 주문<b>{amount(item.orders,'건')}</b></div>
    </div>
    <small>{item.period && item.period.start_date+' ~ '+item.period.end_date+' · '}POS 기준 · 환불 미반영</small>
  </>;
  const line=data.sales_goal;
  const goal=line ? undefined : data.growth_goal;
  const hurdles=goal?.execution;
  const selected=options.findIndex((o,i)=>!o.blocked && (data.selected_index==null ? o.action===data.recommendation : data.selected_index===i+1));
  const order=options.map((_,i)=>i).sort((a,b)=>Number(b===selected)-Number(a===selected));
  return <>
  {line && <section className="eatlog-ai-read-card eatlog-ai-options eatlog-ai-summary">
    <strong>{line.menu_name || '선택 구간'} {buckets} 항목 매출 {line.percent}% 성장 목표</strong>
    <div className="eatlog-ai-figures">
      <div>목표 금액<b>{amount(line.target,'원')}</b></div>
      <div>추가 필요액<b>{amount(line.difference,'원')}</b></div>
      {line.required_units!=null && <div>필요 판매량<b>{amount(line.required_units,'개')} ({amount(line.additional_units,'개')} 추가)</b></div>}
    </div>
    <small>{line.period.start_date} ~ {line.period.end_date} · 주문 혜택 및 환불 미반영
      {line.required_units!=null && ' · 동일 단가 가정'}</small>
  </section>}
  {goal && hurdles?.calendar_days && <section className="eatlog-ai-read-card eatlog-ai-options eatlog-ai-summary">
    <strong>순결제액 {goal.percent}% 성장 목표</strong>
    <div className="eatlog-ai-figures">
      <div>목표 금액<b>{amount(goal.target,'원')}</b></div>
      <div>추가 필요액<b>{amount(goal.difference,'원')}</b></div>
      <div>하루 평균 추가액<b>{amount(hurdles.daily_gap_krw,'원')}</b></div>
    </div>
    <small>{goal.period.start_date} ~ {goal.period.end_date} · 같은 기간 {hurdles.calendar_days}일 기준</small>
    {hurdles.paid_orders != null && <>
      <strong>목표 달성 조건 비교</strong>
      <div>결제 완료 주문 {amount(hurdles.paid_orders,'건')} 유지 시 건당 <b>{amount(hurdles.extra_krw_per_order_if_count_fixed,'원')} 추가</b></div>
      <div>건당 순액 유지 시 주문 <b>최소 {amount(hurdles.extra_orders_if_net_per_order_fixed,'건')} 추가</b></div>
      {hurdles.combined_case && <div>주문 {amount(hurdles.combined_case.extra_orders,'건')} 추가 시 전체 주문에 건당 <b>{amount(hurdles.combined_case.extra_krw_per_order,'원')} 추가</b></div>}
      <small>주문과 결제·환불 대상이 같다고 가정한 별도 계산입니다.</small>
    </>}
  </section>}
  {(catalog || item) && <section className="eatlog-ai-read-card eatlog-ai-options eatlog-ai-summary">
    <strong>{data.menu || '메뉴'} · {catalog?'등록가 비교':'판매 현황'}</strong>
    {catalog && <>
      <div className="eatlog-ai-benchmark">
        <div>우리 매장<b>{amount(data.registered_price,'원')}</b></div>
        <div>{catalog.stores}곳 {basis} <b>{amount(average?catalog.mean:catalog.median,'원')}</b></div>
        <strong>{basis}의 {amount(catalog.own_to_mean??catalog.own_to_median,'배')}</strong>
      </div>
      <small>잇로그에 등록된 다른 매장의 {catalog.product} 시세</small>
    </>}
    {catalog ?
      <details><summary>가격 범위와 매출 유지 조건</summary>
        <div>등록가 {amount(catalog.low,'원')} ~ {amount(catalog.high,'원')}{!average && ' · 평균 '+amount(catalog.mean,'원')}</div>
        {sales}
        {data.reference_stress && <div>같은 구성으로 {basis}에 팔 때 매출 유지에 필요한 수량
          <b> {amount(data.reference_stress.baseline_units,'개')} → 최소 {amount(data.reference_stress.minimum_units,'개')}</b>
          <small>등록가 기준 가정이며 권장 가격은 아닙니다.</small></div>}
      </details>
    : sales}
  </section>}
  <section className="eatlog-ai-read-card eatlog-ai-options">
    <strong>{price?data.menu+' · 가격별 가정':'대안 비교'}</strong>
    {data.discount_test && <>
      <strong>{amount(data.discount_test.percent,'%')} 할인 시 {data.discount_test.required_multiple
        ? '매출 유지에 기존 판매량의 약 '+Number(data.discount_test.required_multiple).toLocaleString('ko-KR',{maximumFractionDigits:3})+'배 필요'
        : '판매량 증가만으로 기존 양의 매출 유지 불가'}</strong>
      <small>{data.discount_test.basis}</small>
    </>}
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
    {order.map((i,rank)=>{
      const o=options[i];
      return <details className={'eatlog-ai-option'+(selected===i?' chosen':'')} key={i} open={selected===i}>
      <summary><span><b>{rank+1}안</b>{o.action}{selected===i && (o.scope==='pilot'?' · 조건부 시험 추천':' · 추천')}</span></summary>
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
    <strong>{data.menu} · {sample.area} A등급 공개 가격 비교</strong>
    <small>{sample.rows[0].unit} 기준 · {sample.rows.length}곳 표본</small>
    {sample.rows.map(r=><div key={r.seller}>{r.seller} · {r.month} {r.reference && '['+r.reference+']'} · {amount(r.price,'원')}</div>)}
    <strong>중앙값 {amount(sample.median,'원')} · 평균 {amount(sample.mean,'원')}</strong>
    <span>범위 {amount(sample.low,'원')} ~ {amount(sample.high,'원')}</span>
    {sample.own!=null ? <span>등록가 {amount(sample.own,'원')} · 중앙값 대비 {amount(sample.difference,'원')} ({amount(sample.difference_pct,'%')})</span>
      : <small>자사 판매 단위나 구성 확인 전에는 가격 차이를 계산하지 않습니다.</small>}
    <small>공개 자료에서 확인한 표본입니다. 지역 전체 시세와 실제 거리는 확인되지 않았습니다.</small>
  </section> : null}
  {grades?.samples.map(group=><section key={group.unit} className="eatlog-ai-read-card eatlog-ai-options">
    <strong>{grades.area} {grades.product} · B등급 메뉴판 표시가</strong>
    <small>{grades.checked} 조회 · {group.unit} · {group.rows.length===1?'단일 사례':group.rows.length+'곳'}</small>
    {group.rows.map((row,i)=><div key={row.url}>
      {/^https:\/\/(?:www\.)?(?:diningcode\.com\/profile\.php\?rid=[A-Za-z0-9]{6,16}|bluer\.co\.kr\/restaurants\/[1-9]\d{0,8})$/.test(row.url)
        ? <a href={row.url} target="_blank" rel="noopener noreferrer">메뉴 출처 {i+1}</a> : '공개 메뉴'} · {amount(row.price,'원')}
    </div>)}
    <strong>중앙값 {amount(group.median,'원')} · 평균 {amount(group.mean,'원')}</strong>
    <span>범위 {amount(group.low,'원')} ~ {amount(group.high,'원')}</span>
    <small>조회일은 가격 적용일과 다를 수 있습니다. A등급 통계에서 제외했습니다.</small>
  </section>)}</>;
}
