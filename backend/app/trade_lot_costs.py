"""One acquisition, multiple sale legs; dated caller-supplied cost scenario."""
from decimal import Decimal, localcontext
from .effective_cost_schedule import resolve_cost_assumptions, _decimal, _day

VERSION="tp-lot-costs/1"

def lot_costs(entry, quantity, buy_date, exits, schedule):
    if type(quantity) is not int or quantity<1:
        raise ValueError("invalid acquisition quantity")
    if not isinstance(schedule,dict) or "slippage_bps" not in schedule:
        raise ValueError("explicit cost schedule required")
    if not isinstance(exits,list) or not exits:
        raise ValueError("sale legs required")
    with localcontext() as ctx:
        ctx.prec=50
        buy=_decimal(entry,"entry")
        slip=_decimal(schedule["slippage_bps"],"slippage_bps")/10000
        if buy<=0 or slip>=1:
            raise ValueError("invalid price or slippage")
        start=_day(buy_date,"buy_date")
        buy_value=buy*(1+slip)*quantity
        remaining=quantity
        invested=None
        allocated=Decimal(0)
        last=start
        legs=[]
        total_net=Decimal(0)
        for leg in exits:
            day=_day(leg["date"],"sell_date")
            qty=leg["quantity"]
            price=_decimal(leg["price"],"exit_price")
            if day<=start or day<last or type(qty) is not int or not 0<qty<=remaining or price<=0:
                raise ValueError("invalid sale leg")
            last=day
            sell_value=price*(1-slip)*qty
            rates=resolve_cost_assumptions(buy_date,buy_value,sell_value,schedule,
                        sell_date=leg["date"],require_dated_charges=True)
            d=lambda key: Decimal(rates[key])
            acquisition=buy_value+max(buy_value*d("buy_broker_rate"),d("buy_min_broker_fee"))+buy_value*d("buy_regulatory_rate")
            if invested is None:
                invested=acquisition
            elif invested!=acquisition:
                raise ValueError("inconsistent acquisition costs")
            basis=invested-allocated if qty==remaining else invested*qty/quantity
            allocated+=basis
            remaining-=qty
            sell_fees=max(sell_value*d("sell_broker_rate"),d("sell_min_broker_fee"))+sell_value*d("sell_regulatory_rate")+d("sell_dp_charge")
            pre_tax=sell_value-sell_fees-basis
            tax=max(Decimal(0),pre_tax)*d("capital_gain_tax_rate")
            net=pre_tax-tax
            total_net+=net
            legs.append({"date":leg["date"],"quantity":qty,"allocated_buy_cash":float(basis),
                         "sell_fees":float(sell_fees),"tax":float(tax),"net_pnl":float(net),
                         "schedule_evidence":rates["schedule_evidence"]})
        if remaining:
            raise ValueError("full liquidation required for aggregate net return")
        return {"version":VERSION,"classification":"caller_supplied_lot_cost_scenario",
                "production_eligible":False,"buy_cash":float(invested),
                "net_pnl":float(total_net),"net_return_pct":float(total_net/invested*100),
                "legs":legs,"limitations":["One acquisition fee; each exit leg treated as a separate sale.",
                "Same-day DP charge aggregation and actual tax treatment not certified."]}
