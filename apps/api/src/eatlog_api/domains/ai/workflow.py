"""Side-effect-free action preparation before optional research."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import re
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from ... import auth
from .. import store_campaigns
from . import merchant_records, write_preview, report_fields


FORM = "open_campaign_form"


class UnverifiedAmount(ValueError):
    """A model-selected amount was not supported by the submitted terms."""


FORM_TOOL = {
    "type":"function", "name":FORM, "strict":True,
    "description":"Call alone to open or edit a private campaign form, or dismiss an unfinished form. Only when requested. For both advice and a form call this first with analyze=true. For preparing a previously recommended new coupon use operation=new and recommendation_ref. Never for advice alone, issuing an existing coupon, publication or cancellation of an existing campaign.",
    "parameters":{"type":"object","properties":{
        "operation":{"type":"string","enum":["new","edit","dismiss"]},
        "coupon":{"type":"boolean"}, "analyze":{"type":"boolean"},
        "discount_quote":{"type":["string","null"],"description":"Exact requested fixed coupon discount including 원. Exclude previous, rejected and minimum spend values."},
        "minimum_quote":{"type":["string","null"],"description":"Exact minimum purchase amount including 원, or null."},
        "recommendation_ref":{"type":["string","null"],"description":"Verbatim current request referring to the last recommended coupon. Use only to prepare that proposal. If no card, copy discount_quote and minimum_quote from that single recommendation in the last assistant answer. Otherwise null."},
        "option_quote":{"type":["string","null"],"description":"Verbatim current option number reference only when choosing a displayed proposal. Otherwise null."},
        "terms_quote":{"type":["string","null"],"description":"Copy the current draft terms verbatim. Exclude analysis targets and rejected terms. Null if neither is given."}},
        "required":["recommendation_ref","operation","coupon","analyze","terms_quote","option_quote","discount_quote","minimum_quote"], "additionalProperties":False}
}


class CampaignInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["create_campaign"]
    title: str = Field(min_length=1,max_length=120)
    start_date: date
    end_date: date
    description: str = Field(default="",max_length=2000)
    coupon: store_campaigns.CouponTerms | None = None

    def proposal(self,zone):
        if self.end_date == date.max or self.end_date < self.start_date:
            raise HTTPException(422, detail={"code":"INVALID_CAMPAIGN_PERIOD"})
        store_campaigns.checked_terms(self.coupon, [])
        return dict(action=self.action,title=self.title.strip(),description=self.description.strip(),
                    starts_at=datetime.combine(self.start_date,time.min,zone).isoformat(),
                    ends_at=datetime.combine(self.end_date+timedelta(days=1),time.min,zone).isoformat(),
                    **({"coupon":self.coupon.model_dump()} if self.coupon else {}))


def result(answer,views=None,used=None):
    return dict(answer=answer,read_views=views or [],tools_used=used or [],confirmations=[],
                reservation_execution_available=False,store_cards=[],ui_actions=[])


def context(account,store):
    if not store or not write_preview.current_scope(account,"merchant",store):
        raise HTTPException(403,detail={"code":"AI_WRITE_SESSION_REQUIRED"})
    with auth.connection() as conn:
        merchant_records.check_access(conn,account,store,"crm.campaigns.write")
        return conn.execute("SELECT name,timezone FROM stores WHERE id=%s",(store,)).fetchone()


def preview(form,account,store):
    request=form.proposal(ZoneInfo(context(account,store)["timezone"]))
    card=write_preview.prepare_preview(account,"merchant",store,{"request":request})
    write_preview.remember_request(request)
    return {**result("내용을 확인해 주세요. 발급과 공개는 별도입니다."),"confirmations":[card]}


def intent(text):
    """Legacy customer routing hint only. Never gate merchant tools here."""
    s=re.sub(r"\s+","",text)
    if re.search(r"지말|지않|분석만|조회만|안만들",s):
        return "no_write"
    if re.search(r"어때|어떨|좋을까|필요할까|필요가|할까|도움이|유리할|괜찮|하는법|하는게|하는건",s):
        return "advice"
    verb=r"만들|생성|준비|발행|등록|작성|추가|설정|진행|발급|신청|수정|변경|삭제|취소|철회|호출|배정|처리|공개|지급|접수|확정|바꿔|바꾸|보내|올려|내려"
    if re.search(rf"(?:{verb})(?:해|하려|하고싶|할래|할게|해주세요|고싶|어줘|어주|줘|주세요|부탁|$)",s):
        return "mixed" if re.search("분석|추천|비교|조사|검토|제안",s) else "prepare"
    return "advice" if re.search("추천|조언|제안",s) else "auto"


def fields(text,today,previous=None,*,quotes=None):
    data=dict(previous or {})
    s=re.sub(r"\s+","",text)
    dates=[]
    for m in re.finditer(r"(?:(\d{4})[년./-])?(\d{1,2})[월./-](\d{1,2})일?",s):
        try:
            dates.append(date(int(m[1] or today.year),int(m[2]),int(m[3])))
        except ValueError:
            return {}
    weekday=re.search(r"(다음|이번|다다음)주([월화수목금토일])요일",s)
    start=None
    if weekday:
        start=today+timedelta(days=7*{"이번":0,"다음":1,"다다음":2}[weekday[1]]-today.weekday()+"월화수목금토일".index(weekday[2]))
    elif dates:
        start=dates[0]
    else:
        for i,word in enumerate(("오늘","내일","모레")):
            if word in s:
                start=today+timedelta(days=i)
                break
    if start:
        data["start_date"]=start.isoformat()
        data.pop("end_date",None)
    if len(dates)==2:
        data["end_date"]=dates[1].isoformat()
    elif data.get("start_date"):
        span=re.search(r"(일주일|한주|이주일|하루|(\d{1,3})(일간|일동안|주간|주동안|주일))",s)
        if span:
            days={"일주일":7,"한주":7,"이주일":14,"하루":1}.get(span[1])
            if days is None:
                days=int(span[2])*(7 if span[3].startswith("주") else 1)
            if days and (date.max-date.fromisoformat(data["start_date"])).days>=days:
                data["end_date"]=(date.fromisoformat(data["start_date"])+timedelta(days=days-1)).isoformat()
    if quotes is not None:
        from .economic_analysis import quoted_quantity
        for key, excerpt in quotes.items():
            if excerpt is None:
                continue
            amount = quoted_quantity(text, excerpt, "원") if isinstance(excerpt, str) else None
            if amount is None or amount != int(amount) or not 0 < amount <= 2147483647:
                raise UnverifiedAmount("Unverified campaign amount")
            data[key] = int(amount)
    else:
        # Legacy drafts and the separate write preview still require local grounding.
        for m in re.finditer(r"(?<![\d.,-])(\d+(?:,\d{3})*(?:\.\d+)?)(만|천|백)?원",s):
            amount=Decimal(m[1].replace(",",""))*{None:1,"만":10000,"천":1000,"백":100}[m[2]]
            if not 0<amount<=2147483647 or amount!=int(amount):
                continue
            before,after=s[:m.start()],s[m.end():]
            if after.startswith(("이상","부터")) or re.search(r"최소결제(?:금액|액)?(?:은|을|는|이)?$",before):
                data["minimum_payment_amount"]=int(amount)
            elif after.startswith(("할인","깎","쿠폰")) or re.search(r"할인(?:금액|액)?(?:은|을|는|이)?$",before):
                data["discount_amount"]=int(amount)
    for m in re.finditer(r"(쿠폰|캠페인)(?:명| 이름)?(?:은|는|을|를|:)?\s*['\"“]([^'\"”]{1,120})['\"”]",text):
        data["name" if m[1]=="쿠폰" else "title"]=m[2]
    return data


def campaign_draft(message,history,account,store,*,form=None,request=None):
    """Only a model-selected form or create_campaign preview may start a draft."""
    if form is None and request is None:
        return None
    if request is not None and (form is not None or not isinstance(request,dict)
                                or request.get("action")!="create_campaign"):
        raise ValueError("Invalid campaign action")
    last=history[-1] if history and history[-1].get("role")=="assistant" else {}
    prior=next((v for v in last.get("read_views",[]) if v.get("kind")=="campaign_input"),None)
    options=next((v for v in last.get("read_views",[]) if v.get("kind")=="decision_options"),None)
    terms = message
    quotes = None
    if form is not None:
        if (not isinstance(form,dict) or set(form) - {"recommendation_ref","terms_quote","option_quote","discount_quote","minimum_quote"} != {"operation","coupon","analyze"}
                or form["operation"] not in ("new","edit","dismiss")
                or type(form["coupon"]) is not bool or type(form["analyze"]) is not bool):
            raise ValueError("Invalid campaign form")
        # Older tool responses have no quote. Never treat a fabricated or
        # privacy-transformed excerpt as a source of financial terms.
        if form["analyze"] or "option_quote" in form:
            terms = ""
        if "terms_quote" in form:
            quote = form["terms_quote"]
            if quote is not None and not isinstance(quote,str):
                raise ValueError("Invalid campaign excerpt")
            terms = quote if quote and quote in message else ""
        if form["operation"] in ("edit","dismiss") and not prior:
            return result("수정하거나 닫을 미제출 양식이 없습니다. 변경한 내용은 없습니다.")
        if form["operation"]=="dismiss":
            return result("입력을 종료했어요. 생성하거나 발급한 쿠폰은 없습니다.")
        if "discount_quote" in form or "minimum_quote" in form:
            quotes = dict(discount_amount=form.get("discount_quote"), minimum_payment_amount=form.get("minimum_quote"))
        follow = form["operation"]=="edit"
        coupon = form["coupon"]
    else:
        follow = bool(prior)
        coupon = request.get("coupon") is not None
    reference = form.get("recommendation_ref") if form else None
    if reference is not None:
        if (not isinstance(reference,str) or not reference.strip() or reference not in message
                or not coupon or follow or form.get("option_quote")):
            raise ValueError("Invalid recommendation reference")
        from .business_decision import owner_options
        selected = [row for chosen,row in owner_options(options or {}) if chosen]
        if len(selected)==1 and selected[0].get("coupon_amount"):
            offer = selected[0]
        elif not selected and not options and quotes and quotes["discount_amount"] and not prior:
            # Only copy the immediately preceding answer into an editable form.
            # Never use assistant text as an issue request or recipient.
            source = last.get("content") or ""
            if re.search(r"\d\s*(%|퍼센트)|정률",source) or not source:
                return result("정액 할인 금액과 최소 결제액을 확인해 주세요. 아직 발급하지 않았습니다.")
            amounts = fields(source,date.today(),quotes=quotes)
            offer = dict(action="직전 추천 쿠폰",coupon_amount=amounts["discount_amount"])
            if "minimum_payment_amount" in amounts:
                offer["coupon_minimum"] = amounts["minimum_payment_amount"]
            quotes = {}
        else:
            return result("직전 추천에서 사용할 정액 쿠폰을 하나로 확인하지 못했어요. 할인 금액과 최소 결제액을 알려 주세요.")
    elif form is not None and "option_quote" in form:
        quote = form["option_quote"]
        if quote is not None and (not isinstance(quote,str) or not quote.strip() or quote not in message):
            raise ValueError("Invalid option excerpt")
        offer = (selected_offer(quote,options) or {}) if quote else None
    else:
        # Legacy forms predate option_quote. Only the selected form may resolve a card.
        offer = selected_offer(terms,options) if form else None
    if offer is not None:
        if not offer or offer.get("blocked") or offer.get("prerequisite") or offer.get("scope")=="review":
            return result("실행할 수 있는 대안 번호와 조건을 다시 확인해 주세요. 변경한 내용은 없습니다.")
        if offer.get("trial_discount") or "%" in offer["action"]:
            return result("정률 할인은 쿠폰으로 등록할 수 없어요. 정액 할인 금액과 최소 결제액을 알려 주세요.")
        if offer.get("coupon_amount") or coupon:
            if not offer.get("coupon_amount"):
                return result("선택한 대안에 쿠폰 조건이 없습니다. 새 쿠폰을 만들지 확인해 주세요.")
            row=context(account,store)
            values={key:offer[k] for key,k in (("discount_amount","coupon_amount"),("minimum_payment_amount","coupon_minimum")) if k in offer}
            values=fields(terms,datetime.now(ZoneInfo(row["timezone"])).date(),values,quotes=quotes)
            if reference:
                label = f"{values['discount_amount']:,}원 할인 쿠폰"
                values.setdefault("name",label)
                values.setdefault("title",label)
            return result("선택한 제안 · "+offer["action"]+"\n금액과 적용 기간을 확인해 주세요. 아직 생성·발급되지 않았습니다.",
                [dict(kind="campaign_input",store_name=row["name"],coupon=True,fields=values)])
    row=context(account,store)
    if re.search(r"\d\s*(%|퍼센트)|정률",terms):
        return result("현재 정액 할인만 등록할 수 있어요. 원화 할인 금액을 지정해 주세요. 아직 생성하지 않았습니다.")
    coupon=coupon or bool(follow and prior.get("coupon"))
    values=fields(terms,datetime.now(ZoneInfo(row["timezone"])).date(),prior["fields"] if follow else None,quotes=quotes)
    card=dict(kind="campaign_input",store_name=row["name"],coupon=coupon,fields=values)
    note="캠페인에 쿠폰 조건을 저장합니다. 고객 발급과 앱 공개는 별도 승인이 필요해요." if coupon else "캠페인 운영 정보를 확인해 주세요."
    if re.search(r"수량|\d+\s*(장|개)",terms):
        note+=" 생성 단계에서는 발급 수량을 지정할 수 없어요."
    elif request is not None:
        try:
            form=CampaignInput(action="create_campaign",**{k:values.get(k) for k in ("title","start_date","end_date")},
                coupon={k:values.get(k) for k in ("name","minimum_payment_amount","discount_amount")} if coupon else None)
        except ValidationError:
            pass
        else:
            return preview(form,account,store)
    return result(note,[card])


def periods(today):
    first=today.replace(day=1)
    end=first-timedelta(days=1)
    prev=end.replace(day=1)
    return [(report_fields.CALENDAR_LABELS[0],prev,end),(report_fields.CALENDAR_LABELS[1],first,today),
            (report_fields.CALENDAR_LABELS[2],prev,prev.replace(day=min(today.day,end.day)))]


def calendar_comparison(account, store, today, budget, *, orders, visits):
    from . import audit, harness, read_views
    include_orders, include_visits = orders, visits
    views,used,lines=[],[],[]
    ledger=audit.current()
    def read(name,params,label):
        from datetime import timezone
        if not budget.take(name,params):
            raise ValueError("duplicate period")
        started=datetime.now(timezone.utc)
        status="failed"
        try:
            item=harness.dispatch(name,params,account,"merchant",store)
            if item.get("status") not in ("ok","no_results"):
                raise HTTPException(422,detail={"code":"AI_PERIOD_UNAVAILABLE"})
            view=read_views.project(name,item)
            if view:
                if name=="store_recorded_payments":
                    for key in ("previous","previous_start","previous_end"):
                        view.pop(key,None)
                views.append({**view,"comparison_label":label})
            if name not in used:
                used.append(name)
            status="completed"
            return item
        finally:
            if ledger:
                ledger.tool(name,status,started)
    def peak(rows, key, bucket, unit):
        counts={}
        for r in rows:
            hour=int(r[bucket])
            counts[hour]=counts.get(hour,0)+int(r[key])
        if not counts or not max(counts.values()):
            return ""
        highest=max(counts.values())
        hours=", ".join(f"{h}시" for h,v in sorted(counts.items()) if v==highest)
        return f" (최다 {hours} 각 {highest:,}{unit})" if "," in hours else f" (최다 {hours} {highest:,}{unit})"
    figures=[]
    windows=periods(today)
    for index,(label,first,last) in enumerate(windows):
        if index==2 and last==windows[0][2]:
            figures.append(figures[0])
            continue
        params=dict(start_date=first.isoformat(),end_date=last.isoformat())
        totals=read("store_recorded_payments",params,label)["current"]
        figures.append({t["currency"]:Decimal(t["net_amount"]) for t in totals})
        line=f"{label} ({first} ~ {last})"
        for t in totals:
            unit="원" if t["currency"]=="KRW" else " "+t["currency"]
            line+=" · "+" / ".join(title+" "+format(Decimal(t[key]),",f").rstrip("0").rstrip(".")+unit
                if "." in str(t[key]) else title+" "+format(Decimal(t[key]),",f")+unit
                for title,key in zip(("결제","환불","순결제"),("paid_amount","refund_amount","net_amount")))
        if not totals:
            line+=" · 결제·환불 기록 없음"
        if index<2 and (include_orders or include_visits):
            if include_orders:
                segments=read("store_pos_segments",{**params,"dimension":"hour"},label)["segments"]
                if segments:
                    orders=sum(int(r["orders"]) for r in segments)
                    units=sum(Decimal(r["units"]) for r in segments)
                    amount=format(units,",f")
                    if "." in amount:
                        amount=amount.rstrip("0").rstrip(".")
                    line+=f" · 주문 {orders:,}건"+peak(segments,"orders","bucket","건")+f" / 판매 {amount}개"
                else:
                    line+=" · 주문 기록 없음"
            if include_visits:
                visits=read("store_operations_report",params,label)
                line+=f" · 방문 {visits['visit_count']:,}건 / {visits['guest_count']:,}명" if visits["visit_count"] else " · 방문 기록 없음"
                line+=peak(visits.get("hourly_arrivals",[]),"guest_count","hour","명")
        lines.append(line)
    if today.day<=windows[0][2].day:
        for unit,value in figures[1].items():
            base=figures[2].get(unit)
            if base is not None and base>0:
                lines.append(f"같은 일수 기준 순결제액({unit}) 변화 {(value-base)*100/base:+.1f}%")
    lines.append("이번 달은 오늘까지의 잠정 집계입니다. 결제일과 환불일 기준이며 주문 수량에는 환불이 반영되지 않습니다.")
    return result("\n\n".join(lines),views,used)

def selected_offer(message, prior):
    """Resolve a reference to the numbered option card. Never issue a coupon here."""
    if not prior:
        return None
    ordinals={"첫":1,"한":1,"두":2,"세":3,"네":4}
    matches=re.findall(r"(?<!\d)([첫한두세네]|\d{1,2})\s*(?:번(?:째|안)?|안)(?=으로|을|의|과|와|이랑|은|도|만|[^\w]|$)",message)
    if not matches:
        return None
    if len(matches)!=1:
        return {}
    token=matches[0]
    index=(int(token) if token.isdigit() else ordinals[token])-1
    from .business_decision import owner_options
    options=owner_options(prior)
    if not 0<=index<len(options):
        return {}
    return options[index][1]
