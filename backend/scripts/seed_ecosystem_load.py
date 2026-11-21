"""Local PostgreSQL-only synthetic performance fixture (no production records).

This fixture creates one isolated load-test dairy. DO NOT use on production.
Use DEMO_LOGIN_PASSWORD and DAIRYAI_LOAD_MODE=yes with localhost DATABASE_URL.
"""
from __future__ import annotations

import argparse
import json
import os
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import insert
from sqlalchemy.orm import Session

from app.database import SessionLocal, url
from app.models import (
    Customer, Dairy, DairyMembership, MilkRateChart, User,
    V3FarmerLogin, V3MilkCollection, V3MilkQualityTest, V3MilkValuation,
    V3Notification, V3OutboxEvent,
)
from app.security import hash_password


def main():
    args = argparse.ArgumentParser()
    args.add_argument('--farmers', type=int, default=2500)
    args.add_argument('--days', type=int, default=10)
    args.add_argument('--spare-farmers', type=int, default=1000,
                      help='Additional farmers for unique load-test writes')
    args = args.parse_args()
    password = os.getenv('DEMO_LOGIN_PASSWORD', '')
    if os.getenv('DAIRYAI_LOAD_MODE') != 'yes' or not url.startswith('postgresql') or not any(
        x in url.lower() for x in ('localhost', '127.0.0.1')
    ):
        raise SystemExit('Safety check: requires DAIRYAI_LOAD_MODE=yes and local PostgreSQL')
    if len(password) < 12 or not (1 <= args.farmers <= 50000 and 1 <= args.days <= 30 and 201 <= args.spare_farmers <= 30000):
        raise SystemExit('Use DEMO_LOGIN_PASSWORD >=12 chars and valid counts (farmers <=50000, days <=30)')
    with SessionLocal() as db:
        if db.query(Dairy).filter_by(dairy_code='V3LOAD').first():
            raise SystemExit('Fixture V3LOAD already exists; use a fresh DB rather than overwrite data')
        dairy=Dairy(name='DairyAI Load Test — FICTIONAL',dairy_code='V3LOAD',preferred_language='mr')
        db.add(dairy)
        db.flush()
        users={}
        for role in ('OWNER','COLLECTOR','TESTER','FARMER'):
            account=User(name=f'Demo {role.title()}',email=f'v3-{role.lower()}@demo.invalid',password_hash=hash_password(password))
            db.add(account)
            db.flush()
            db.add(DairyMembership(dairy_id=dairy.id,user_id=account.id,role=role))
            users[role]=account
        farmer_data=[{'dairy_id':dairy.id,'code':f'F{i:06d}','name':f'Synthetic Farmer {i:06d}',
                      'phone':'', 'village':'TEST DATA'} for i in range(1,args.farmers+args.spare_farmers+1)]
        ids=[]
        for off in range(0,len(farmer_data),2000):
            result=db.execute(insert(Customer).returning(Customer.id),farmer_data[off:off+2000])
            ids.extend(x[0] for x in result)
        db.flush()
        # The demo farmer has NO entries yet; collect morning/evening live to test all three UIs.
        db.add(V3FarmerLogin(dairy_id=dairy.id,user_id=users['FARMER'].id,farmer_id=ids[args.farmers]))
        rate=MilkRateChart(dairy_id=dairy.id,version=1,name='DEMO fixed rate 38.50',milk_type='cow',
                           chart_type='FIXED_RATE',status='ACTIVE',effective_from=date.today()-timedelta(days=40),
                           fixed_rate=Decimal('38.50'),match_policy='EXACT_MATCH',created_by=users['OWNER'].id)
        db.add(rate)
        db.flush()
        # Bulk seed 2 daily collections / farmer. This is the realistic read load.
        now=date.today()
        data=[]
        for i,farmer_id in enumerate(ids[:args.farmers],1):
            for days_back in range(args.days):
                day=now-timedelta(days=days_back)
                for shift in ('morning','evening'):
                    data.append(dict(dairy_id=dairy.id,farmer_id=farmer_id,collector_id=users['COLLECTOR'].id,
                                     collection_date=day,shift=shift,milk_type='cow',
                                     quantity_litres=Decimal('8.500') if shift=='morning' else Decimal('7.250'),
                                     client_request_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f'load-{i}-{days_back}-{shift}')),
                                     state='RECEIVED',version=1))
                    if len(data)==2000:
                        db.execute(insert(V3MilkCollection),data)
                        data.clear()
        if data:
            db.execute(insert(V3MilkCollection),data)
        db.flush()
        # Give the demo farmer two confirmed personal test results and actual notification records.
        example=db.query(V3MilkCollection).filter_by(dairy_id=dairy.id,farmer_id=ids[0]).order_by(
            V3MilkCollection.collection_date.desc()).limit(2).all()
        for coll in example:
            coll.state='PRICED'
            coll.version=2
            test=V3MilkQualityTest(dairy_id=dairy.id,collection_id=coll.id,
                                   fat=Decimal('4.200'),snf=Decimal('8.500'),tested_by=users['TESTER'].id)
            db.add(test);db.flush()
            amount=(Decimal(coll.quantity_litres)*Decimal('38.50')).quantize(Decimal('0.01'))
            db.add(V3MilkValuation(dairy_id=dairy.id,collection_id=coll.id,quality_test_id=test.id,
                                   rate_chart_id=rate.id,rate_per_litre=Decimal('38.50'),amount=amount))
            for kind,title,msg in (
                ('MILK_COLLECTED','दूध स्वीकारले',f'{coll.quantity_litres} L | तपासणी सुरू'),
                ('QUALITY_CONFIRMED','दूध दर निश्चित',f'FAT 4.2 | SNF 8.5 | ₹{amount}'),
            ):
                note=V3Notification(dairy_id=dairy.id,farmer_id=coll.farmer_id,
                                    collection_id=coll.id,kind=kind,title=title,message=msg)
                db.add(note);db.flush()
                db.add(V3OutboxEvent(dairy_id=dairy.id,notification_id=note.id,event_type=kind))
        db.commit()
        info={'dairy_code':dairy.dairy_code,'dairy_id':dairy.id,'seeded_farmers':args.farmers,
              'days':args.days,'collections':args.farmers*args.days*2,
              'first_farmer_id':ids[0], 'spare_farmer_start':ids[args.farmers+1], 'spare_farmer_count':args.spare_farmers-1,
              'demo_farmer_id':ids[args.farmers],
              'logins':{role:f'v3-{role.lower()}@demo.invalid' for role in users}}
        out=Path(__file__).resolve().parents[2]/'dev'/'load'/'fixture.json'
        out.write_text(json.dumps(info,indent=2),encoding='utf-8')
        print(json.dumps(info,indent=2))
        print(f'Fixture metadata saved to {out} (no passwords).')
        print('Live 3-role flow: collector logs farmer ID demo_farmer_id, owner tests it, farmer logs in to see notifications.')

if __name__ == '__main__':
    main()
