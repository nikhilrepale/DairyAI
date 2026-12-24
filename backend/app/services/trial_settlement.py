"""Read-only what-if settlement. Never mutate valuations, notifications or ledgers."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from ..models import ScanRow, V3MilkCollection, V3MilkValuation
from .bakshis import quote
from .finance_v39 import InvalidFinancialRule
from .settlements import SettlementService, SettlementIssue, cash, dec, ZERO


class TrialSettlementService(SettlementService):
    def __init__(self, db, dairy_id, request):
        super().__init__(db,dairy_id)
        self.trial=request
        self.rules={row.farmer_id:row for row in request.rows}
        self.v3_meta={}
        if self.rules:
            for row, valuation in db.query(V3MilkCollection,V3MilkValuation).join(
                    V3MilkValuation,V3MilkValuation.collection_id==V3MilkCollection.id).filter(
                    V3MilkCollection.dairy_id==dairy_id,V3MilkValuation.dairy_id==dairy_id,
                    V3MilkCollection.collection_date.between(request.start,request.end)).all():
                self.v3_meta[row.id]=valuation

    def _anamat_override(self, farmer_id):
        row=self.rules.get(farmer_id)
        return row.anamat_per_litre if row else None

    def _difference_override(self, farmer_id):
        row=self.rules.get(farmer_id)
        return row.difference_per_litre if row else None

    def _prepare_milk_lines(self, customer, milk_lines):
        rule=self.rules.get(customer.id)
        v2_meta={r.id:r for r in self._batch['milk_rows'].get(customer.id,[])}
        for line in milk_lines:
            line['trial_original_amount']=line['amount']
            line['trial_original_rate']=line['rate']
            if not rule or rule.bakshis_mode=='KEEP' or line['milk_type']!='cow':
                continue
            meta=(self.v3_meta.get(line['v3_collection_id']) if line['source']=='V3'
                  else v2_meta.get(line['scan_row_id']))
            if meta is None:
                raise SettlementIssue('TRIAL_RATE_UNKNOWN',customer,self._center_name(customer.center_id),
                                      'Original price unavailable')
            adjustment=meta.bakshis_rate_adjustment
            if adjustment is None and meta.bakshis_mode is not None:
                if line['source']=='V3':
                    adjustment=dec(meta.bakshis_rate) if meta.bakshis_added_to_chart else ZERO
                else:
                    raise SettlementIssue('TRIAL_RATE_UNKNOWN',customer,self._center_name(customer.center_id),
                                          'Cannot safely reconstruct this historical price')
            chart_rate=dec(line['rate'])-dec(adjustment)
            dairy=SimpleNamespace(per_litre=self.trial.bonus_per_litre,chart_basis=self.trial.chart_basis)
            farmer=SimpleNamespace(mode=rule.bakshis_mode)
            milk=SimpleNamespace(dairy_id=self.dairy_id,farmer_id=customer.id,
                     milk_type=line['milk_type'],collection_date=date.fromisoformat(line['date']))
            from .rate_charts import RateChartError
            try:
                rate,amount,meta=quote(self.db,milk,chart_rate,dec(line['litres']),rules=(dairy,farmer),managed=False)
            except RateChartError as exc:
                raise SettlementIssue('TRIAL_RATE_UNKNOWN',customer,self._center_name(customer.center_id),str(exc)) from exc
            line['rate'],line['amount']=str(rate),str(amount)
            line['bakshis_mode']=meta['bakshis_mode']
            line['bakshis_rate']=str(meta['bakshis_rate'])
            line['bakshis_withheld']=str(meta['bakshis_withheld'])
            line['modern_deferred']=bool(meta['bakshis_withheld'])
        return milk_lines

    def customer_preview(self, customer, start, end):
        try:
            bill=super().customer_preview(customer,start,end)
        except InvalidFinancialRule as exc:
            raise SettlementIssue('TRIAL_DIFFERENCE',customer,self._center_name(customer.center_id),str(exc)) from exc
        original=sum((cash(r['trial_original_amount']) for r in bill['milk_lines']),ZERO)
        bill.update(trial=True,trial_original_milk_amount=str(original),
                    trial_milk_price_change=str(cash(dec(bill['milk_amount'])-original)))
        return bill
