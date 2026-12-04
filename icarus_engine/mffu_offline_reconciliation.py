"""Offline synthetic execution reconciliation; no network, credentials or broker authority.

The baseline explicitly precedes every event. Sequence completeness is a fixture
contract, not a statement about NinjaTrader or exchange sequence completeness.
Fees are the net sum of active fixture executions, not account P&L.
"""
from collections import Counter
from decimal import Decimal, InvalidOperation
import re

_MAX_EVENTS=10000
_MAX_QTY=1000000
_MAX_POSITIONS=1000

def _label(value):
    if not isinstance(value,str) or not value.strip() or value!=value.strip() or len(value)>128 or any(ord(c)<32 for c in value):
        raise ValueError("INVALID_IDENTITY")
    return value

def _integer(value,minimum,maximum):
    if type(value) is not int or not minimum<=value<=maximum:
        raise ValueError("INVALID_INTEGER")
    return value

def _money(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?",value):
        raise ValueError("INVALID_FEE")
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("INVALID_FEE") from exc

def _format(value):
    result=format(value,"f")
    return result.rstrip("0").rstrip(".") if "." in result else result

def _exact(obj,keys):
    if not isinstance(obj,dict) or set(obj)!=set(keys):
        raise ValueError("INVALID_FIXTURE_SCHEMA")

def _positions(obj):
    if not isinstance(obj,dict) or len(obj)>_MAX_POSITIONS:
        raise ValueError("INVALID_POSITIONS")
    result={}
    for key,value in obj.items():
        _label(key)
        _integer(value,-_MAX_QTY,_MAX_QTY)
        if value:
            result[key]=value
    return result

def reconcile_fixture(fixture):
    result={"schema":"icarus.synthetic-fill-comparison/1","synthetic_only":True,
            "broker_reconciled":False,"execution_authorized":False,
            "matches":False,"positions":None,"fees":None,"position_differences":None,
            "fee_difference":None,"blockers":[]}
    try:
        _exact(fixture,("schema","account","baseline","end_sequence","complete_fixture","events","expected"))
        if fixture["schema"]!="icarus.synthetic-fill-fixture/1" or fixture["complete_fixture"] is not True:
            raise ValueError("INCOMPLETE_OR_UNSUPPORTED_FIXTURE")
        _label(fixture["account"])
        baseline=fixture["baseline"]
        expected=fixture["expected"]
        _exact(baseline,("sequence","positions"))
        _exact(expected,("positions","fees"))
        first=_integer(baseline["sequence"],0,2**63-1)
        end=_integer(fixture["end_sequence"],first,2**63-1)
        rows=fixture["events"]
        if not isinstance(rows,list) or len(rows)>_MAX_EVENTS or end-first!=len(rows):
            raise ValueError("SEQUENCE_COVERAGE_MISMATCH")
        base=_positions(baseline["positions"])
        wanted=_positions(expected["positions"])
        wanted_fees=_money(expected["fees"])
        active={}
        identities={}
        for seq,row in enumerate(rows,first+1):
            _exact(row,("sequence","execution_id","operation","instrument","side","quantity","fee"))
            if type(row["sequence"]) is not int or row["sequence"]!=seq:
                raise ValueError("SEQUENCE_GAP_OR_REORDER")
            key=_label(row["execution_id"])
            instrument=_label(row["instrument"])
            side=row["side"]
            op=row["operation"]
            if side not in ("BUY","SELL") or op not in ("Add","Update","Remove"):
                raise ValueError("INVALID_EXECUTION_KIND")
            quantity=_integer(row["quantity"],0,_MAX_QTY)
            fee=_money(row["fee"])
            if op=="Remove":
                if quantity!=0 or fee!=0:
                    raise ValueError("INVALID_REMOVAL")
            elif quantity==0:
                raise ValueError("ZERO_EXECUTION")
            identity=(instrument,side)
            if op=="Add":
                if key in identities:
                    raise ValueError("DUPLICATE_EXECUTION_ADD")
                identities[key]=identity
            else:
                if key not in active:
                    raise ValueError("ORPHAN_CORRECTION")
                if identities[key]!=identity:
                    raise ValueError("EXECUTION_IDENTITY_CONFLICT")
            if op=="Remove":
                del active[key]
            else:
                active[key]=(instrument,quantity if side=="BUY" else -quantity,fee)
        positions=Counter(base)
        fees=Decimal(0)
        for instrument,signed,fee in active.values():
            positions[instrument]+=signed
            fees+=fee
        actual=dict(sorted((k,v) for k,v in positions.items() if v))
        differences={k:actual.get(k,0)-wanted.get(k,0) for k in sorted(set(actual)|set(wanted))
                     if actual.get(k,0)!=wanted.get(k,0)}
        fee_difference=fees-wanted_fees
        result.update(positions=actual,fees=_format(fees),position_differences=differences,
                      fee_difference=_format(fee_difference),matches=not differences and fee_difference==0)
        if differences:
            result["blockers"].append("POSITION_MISMATCH")
        if fee_difference:
            result["blockers"].append("FEE_MISMATCH")
    except (ValueError,TypeError,OverflowError) as exc:
        result["blockers"].append(str(exc) if isinstance(exc,ValueError) else "INVALID_FIXTURE")
    return result
