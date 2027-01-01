"""Additive farmer migration with a reviewed, tenant-scoped plan.

No ledger, billing period, existing roll, name, category or payout preference
is changed. Complete mode only fills missing master fields of an exact match.
The old CSV/workbook endpoints are deliberately unchanged.
"""
from __future__ import annotations

import hashlib
import json
import unicodedata
from collections import Counter, defaultdict

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from ..models import AuditLog, CenterFarmer, Customer, DairyCenter, FarmerMasterProfile
from .audit import record_audit
from .banking import BankConfigurationError, encrypt_details, validate_details
from .bank_branches import remember_branch
from .farmer_contacts import lock_farmer_contacts, normalized_phone
from .farmer_import import (AADHAAR, PAN, PHONE, _mapping, canonical_roll,
                            read_workbook)
from .master_codes import center_code
from .roll_numbers import lock_center, next_free_roll

ACTION = 'farmer_migration_v544'


def normalized_name(value):
    return ' '.join(unicodedata.normalize('NFKC', value or '').casefold().split())


def roll_key(value):
    return canonical_roll(str(value or '').translate(str.maketrans('०१२३४५६७८९','0123456789')))


def hash_json(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


def migration_options(raw):
    """Reject unrecognized controls: preview and commit use one canonical contract."""
    if not isinstance(raw, dict) or set(raw) - {
        'mode', 'default_center', 'mapping', 'decisions', 'milk_category',
        'include_bank', 'include_identity'
    }:
        raise HTTPException(422, 'Invalid migration options')
    mode = raw.get('mode', 'names')
    category = raw.get('milk_category', 'COW1')
    mapping = raw.get('mapping', {})
    decisions = raw.get('decisions', {})
    default = raw.get('default_center')
    if (mode not in ('names', 'full', 'complete') or category not in ('COW1', 'COW2', 'BUFFALO')
        or not isinstance(mapping, dict) or len(mapping) > 1000
        or not isinstance(decisions, dict) or len(decisions) > 1000
        or any(not isinstance(k, str) or not k.isascii() or not k.isdigit()
               or v not in ('skip', 'add') for k, v in decisions.items())
        or any(not isinstance(k, str) or not isinstance(v, dict) for k, v in mapping.items())
        or (default is not None and not isinstance(default, dict))
        or any(type(raw.get(k, False)) is not bool for k in ('include_bank', 'include_identity'))):
        raise HTTPException(422, 'Invalid migration options')
    # In name-only mode no private optional columns are imported inadvertently.
    return dict(mode=mode, milk_category=category, mapping=mapping,
                default_center=default, decisions=decisions,
                include_bank=mode != 'names' and raw.get('include_bank', False),
                include_identity=mode != 'names' and raw.get('include_identity', False))


def _destination_spec(spec):
    if spec is None:
        return
    if set(spec) not in ({'id'}, {'name'}):
        raise HTTPException(422, 'Choose an existing centre or enter a new centre name')


def _plan(db, did, rows, opts, *, locking=False):
    centers = db.query(DairyCenter).filter_by(dairy_id=did, active=True).order_by(DairyCenter.id).all()
    if locking:
        for c in centers:
            lock_center(db, did, c.id)
    center_ids = {c.id: c.name for c in centers}
    source_codes = {r['center'] for r in rows}
    if set(opts['mapping']) - source_codes or set(opts['decisions']) - {str(r['line']) for r in rows}:
        raise HTTPException(422, 'Unknown source centre or row; preview again')
    mapping = dict(opts['mapping'])
    # One source group may inherit the chosen centre. Multiple legacy groups
    # always need explicit mapping so two historical rolls cannot be conflated.
    if len(source_codes) == 1 and opts['default_center'] is not None:
        mapping.setdefault(next(iter(source_codes)), opts['default_center'])
    if len(source_codes) == 1 and len(centers) == 1 and not mapping:
        mapping[next(iter(source_codes))] = {'id': centers[0].id}
    for dest in mapping.values():
        _destination_spec(dest)
    if opts['mode'] == 'complete' and any('name' in d for d in mapping.values()):
        raise HTTPException(422, 'Select existing centres when completing farmer information')
    targets, _ = _mapping(db, did, rows, mapping, {})
    query = db.query(Customer).filter_by(dairy_id=did).order_by(Customer.id)
    if locking:
        query = query.with_for_update()
    farmers = query.all()  # Include inactive records to protect old roll numbers.
    known_rolls = defaultdict(list)
    known_names = defaultdict(list)
    occupied = defaultdict(set)
    phones = defaultdict(set)
    for farmer in farmers:
        roll = roll_key(farmer.code)
        known_rolls[farmer.center_id, roll].append(farmer)
        known_names[farmer.center_id, normalized_name(farmer.name)].append(farmer)
        occupied[farmer.center_id].add(roll)
        if farmer.active and farmer.phone:
            phones[normalized_phone(farmer.phone)].add(farmer.id)
    profile_query=db.query(FarmerMasterProfile).filter_by(dairy_id=did).order_by(FarmerMasterProfile.farmer_id)
    if locking:profile_query=profile_query.with_for_update()
    profiles = {p.farmer_id:p for p in profile_query.all()}
    selected = [dict(r, target=targets.get(r['center']), decision=opts['decisions'].get(str(r['line']),''))
                for r in rows]
    rolls = Counter((r['target'], roll_key(r['roll'])) for r in selected
                    if r['decision'] != 'skip' and r['name'] and r['roll'] and r['target'] is not None)
    names = Counter((r['target'], normalized_name(r['name'])) for r in selected
                    if r['decision'] != 'skip' and r['name'] and r['target'] is not None)
    plan = []
    for r in selected:
        dest, line = r['target'], r['line']
        name, roll = r['name'], roll_key(r['roll'])
        old = None
        status, reason = 'ready', ''
        duplicate_name = False
        if r['decision'] == 'skip':
            status, reason = 'skipped', 'Skipped by reviewer'
        elif not name:
            status, reason = 'skipped', 'Name missing; no farmer created'
        elif not r['name_ok'] or not 2 <= len(name) <= 120:
            status, reason = 'blocked', 'Review the farmer name'
        elif dest is None:
            status, reason = 'unmapped', 'Select a collection centre'
        elif r['roll'] and (len(r['roll']) > 30 or not roll):
            status, reason = 'blocked', 'Invalid roll number'
        elif r['roll'] and rolls[dest, roll] > 1:
            status, reason = 'blocked', 'Same roll occurs more than once in this centre'
        elif r['roll'] and known_rolls[dest, roll]:
            matches = known_rolls[dest, roll]
            # One active identity with an exact name is the only automatic match.
            active = [f for f in matches if f.active]
            if len(active) == 1 and normalized_name(active[0].name) == normalized_name(name):
                old = active[0]
                status, reason = 'existing', 'Existing farmer kept unchanged'
            else:
                status, reason = 'blocked', 'Roll belongs to a different or inactive farmer'
        elif opts['mode'] == 'complete':
            status, reason = 'blocked', 'Use the existing farmer roll and exact name'
        elif r['roll'] and any(normalized_name(f.name)==normalized_name(name) for f in known_rolls[None,roll]):
            status, reason = 'blocked', 'Matching farmer has no centre; assign their centre first'
        elif not r['roll'] and (known_names[dest,normalized_name(name)] or known_names[None,normalized_name(name)] or names[dest,normalized_name(name)] > 1):
            duplicate_name = True
            if r['decision'] != 'add':
                status, reason = 'duplicate', 'Same name in this centre or unassigned; skip or explicitly add a different farmer'
        if status == 'ready' and r['roll']:
            # Reserve all original rolls before allocating any automatic numbers.
            occupied[dest].add(roll)
        plan.append(dict(row=r, status=status, reason=reason, old=old, roll=r['roll'] or '',
                         duplicate_name=duplicate_name, fields={}, warnings=[]))

    # Explicit duplicates by roll stay blocked; duplicate names only require a
    # choice if the roll is absent. Automatic allocation includes inactive rolls.
    for p in plan:
        if p['status']=='ready' and not p['roll']:
            dest=p['row']['target']
            p['roll']=next_free_roll(occupied[dest])
            occupied[dest].add(p['roll'])
    if opts['mode']=='names':
        return plan, centers, profiles

    # Only planned additions / exact existing completions may claim optional data.
    candidates=[p for p in plan if p['status']=='ready' or
                (opts['mode']=='complete' and p['status']=='existing')]
    phone_counts=Counter(normalized_phone(p['row']['phone']) for p in candidates
                         if p['row']['phone'] and (p['old'] is None or not p['old'].phone))
    for p in candidates:
        r, old, fields, warnings=p['row'],p['old'],p['fields'],p['warnings']
        profile=profiles.get(old.id) if old else None
        phone=normalized_phone(r['phone'])
        if r['phone']:
            if old and old.phone:
                if normalized_phone(old.phone)!=phone:warnings.append('Existing mobile kept')
            elif PHONE.fullmatch(phone) and not phones[phone] and phone_counts[phone]==1:
                fields['phone']=phone
            else:warnings.append('Invalid or shared mobile omitted')
        whatsapp=normalized_phone(r['whatsapp'])
        if r['whatsapp']:
            if old and old.whatsapp_phone:
                if normalized_phone(old.whatsapp_phone)!=whatsapp:warnings.append('Existing WhatsApp kept')
            elif PHONE.fullmatch(whatsapp):fields['whatsapp_phone']=whatsapp
            else:warnings.append('Invalid WhatsApp omitted')
        if r['village']:
            if old and old.village:
                if old.village!=r['village']:warnings.append('Existing village kept')
            elif len(r['village'])<=100:fields['village']=r['village']
            else:warnings.append('Village name too long; omitted')
        if opts['include_bank'] and (r['account'] or r['ifsc'] or r['bank']):
            if old and old.bank_details_encrypted:
                warnings.append('Existing bank account kept')
            else:
                try:
                    if r['unsafe_account'] or not r['bank_ok'] or not r['english']:
                        raise BankConfigurationError('Verify account and account holder')
                    fields['bank']=validate_details({'account_number':r['account'],
                        'confirm_account_number':r['account'],'ifsc':r['ifsc'],
                        'bank_name':r['bank'],'beneficiary_name':r['english']})
                except BankConfigurationError:
                    warnings.append('Incomplete or invalid bank details omitted')
        if opts['include_identity']:
            for key, pattern in [('aadhaar', AADHAAR), ('pan', PAN)]:
                value=r[key].upper()
                if not value:continue
                if old and (not profile or getattr(profile,key+'_encrypted')):
                    warnings.append('Existing identity information kept' if profile else 'Complete identity in farmer profile')
                elif pattern.fullmatch(value):fields[key]=value
                else:warnings.append('Invalid identity number omitted')
        if old and fields:
            p['status'],p['reason']='update','Fill missing fields only'
    return plan,centers,profiles


def _public(plan, centers):
    labels={c.id:c.name for c in centers}
    return [
        dict(line=p['row']['line'],source_center=p['row']['center'],name=p['row']['name'],
             roll=p['roll'],center=labels.get(p['row']['target'],p['row']['target']),
             target=p['row']['target'],status=p['status'],reason=p['reason'],
             can_add=p['duplicate_name'],fields=sorted(p['fields']),
             warnings=p['warnings'],farmer_id=p['old'].id if p['old'] else None)
        for p in plan
    ]


def run_migration(db, ctx, payload, filename, options, *, commit=False, expected_digest=''):
    opts=migration_options(options)
    _destination_spec(opts['default_center'])
    rows=read_workbook(payload,filename,require_roll=False)
    did=ctx.dairy.id
    # The requested plan, not just its file hash, is the replay key. The same
    # source file intentionally mapped to another dairy/centre is not suppressed.
    key=hash_json([hashlib.sha256(payload).hexdigest(),opts])
    if commit:
        lock_farmer_contacts(db,did)
    receipts=db.query(AuditLog).filter_by(dairy_id=did,action=ACTION).all()
    replay=any((a.details or {}).get('key')==key for a in receipts)
    plan,centers,profiles=_plan(db,did,rows,opts,locking=commit)
    public=_public(plan,centers)
    digest=hash_json([key,public])
    counts=dict(Counter(p['status'] for p in plan))
    if not commit:
        return {'digest':digest,'already_imported':replay,'rows':public,'counts':counts,
                'source_centers':[{'code':k,'count':n} for k,n in sorted(Counter(r['center'] for r in rows).items())],
                'centers':[{'id':c.id,'name':c.name} for c in centers]}
    if replay:
        return {'imported':0,'updated':0,'already_imported':True}
    if not expected_digest or digest != expected_digest:
        raise HTTPException(409,'Migration plan changed; preview again')
    if any(p['status'] in ('blocked','unmapped','duplicate') for p in plan):
        raise HTTPException(409,'Resolve or skip highlighted rows before importing')
    additions=[p for p in plan if p['status']=='ready']
    updates=[p for p in plan if p['status']=='update']
    if not additions and not updates:
        return {'imported':0,'updated':0,'existing':counts.get('existing',0),'skipped':counts.get('skipped',0)}
    created={}
    try:
        for p in additions:
            target=p['row']['target']
            if isinstance(target,str) and target not in created:
                center=DairyCenter(dairy_id=did,code=center_code(db,did),name=target,active=True)
                db.add(center);db.flush();created[target]=center.id
        for p in additions+updates:
            r, fields, farmer=p['row'],p['fields'],p['old']
            if farmer is None:
                cid=created.get(r['target'],r['target'])
                farmer=Customer(dairy_id=did,center_id=cid,code=p['roll'].strip().upper(),
                                name=r['name'],phone='',village='',active=True)
                db.add(farmer);db.flush()
                db.add(CenterFarmer(dairy_id=did,center_id=cid,farmer_id=farmer.id))
                profile=FarmerMasterProfile(dairy_id=did,farmer_id=farmer.id,
                                           milk_category=opts['milk_category'],bachat_per_litre=0,verified=False)
                db.add(profile)
            else:
                profile=profiles.get(farmer.id)
            for k in ('phone','whatsapp_phone','village'):
                if k in fields:setattr(farmer,k,fields[k])
            if 'bank' in fields:
                farmer.bank_details_encrypted=encrypt_details(fields['bank'])
                remember_branch(db,did,fields['bank'])
            if profile is not None:
                for k in ('pan','aadhaar'):
                    if k in fields:
                        setattr(profile,k+'_encrypted',encrypt_details({k:fields[k]}))
                        if k=='aadhaar':profile.aadhaar_last4=fields[k][-4:]
            record_audit(db,did,ctx.user.id,'farmer_migration_created' if p['old'] is None else 'farmer_migration_completed',
                         'customer',farmer.id,{'fields':sorted(fields)})
        record_audit(db,did,ctx.user.id,ACTION,'dairy',did,
                     {'key':key,'imported':len(additions),'updated':len(updates),'skipped':counts.get('skipped',0)})
        db.commit()
    except (IntegrityError,BankConfigurationError) as exc:
        db.rollback()
        raise HTTPException(409,'Migration conflict or encryption unavailable; no changes saved') from exc
    return {'imported':len(additions),'updated':len(updates),'existing':counts.get('existing',0),
            'skipped':counts.get('skipped',0),'already_imported':False}
