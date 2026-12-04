"""Bounded observation comparison; never complete ledger reconciliation.

Only normalized readback callbacks from the current bridge window are used.
Arrival order is observation order, not exchange sequence. A matched count
cannot prove full execution history, positions, strategy parity or risk.
"""
from collections import Counter

def compare_readback(rows):
    orders={}
    executions={}
    identities={}
    orphan=conflict=duplicate=missing=0
    for row in rows:
        order_id=row["order_id"]
        instrument=row["instrument"]
        if row["kind"]=="ORDER_UPDATE":
            if not order_id:
                missing+=1
                continue
            if order_id in orders and orders[order_id][0]!=instrument:
                conflict+=1
                continue
            orders[order_id]=(instrument,row["filled"])
        elif row["kind"]=="EXECUTION_UPDATE":
            key=row["execution_id"]
            identity=(order_id,instrument)
            operation=row["execution_operation"]
            if not key:
                missing+=1
                continue
            if key in identities and identities[key]!=identity:
                conflict+=1
                continue
            identities[key]=identity
            if operation=="Add":
                if key in executions:
                    if executions[key][2]!=row["execution_quantity"]:
                        conflict+=1
                    else:
                        duplicate+=1
                    continue
                executions[key]=(order_id,instrument,row["execution_quantity"])
            elif operation in ("Update","Remove"):
                if key not in executions:
                    orphan+=1
                    continue
                if operation=="Remove":
                    executions.pop(key)
                else:
                    executions[key]=(order_id,instrument,row["execution_quantity"])
    totals=Counter()
    unmatched=0
    for order_id,instrument,quantity in executions.values():
        if not order_id or order_id not in orders or orders[order_id][0]!=instrument:
            unmatched+=1
        else:
            totals[order_id]+=quantity
    matches=sum(totals[k]==filled for k,(_,filled) in orders.items())
    return {"status":"PARTIAL_WINDOW_COMPARISON_ONLY",
            "order_observation_count":len(orders),
            "active_execution_count":len(executions),
            "observed_quantity_match_count":matches,
            "observed_quantity_mismatch_count":len(orders)-matches,
            "unmatched_execution_count":unmatched,
            "orphan_correction_count":orphan,
            "identity_conflict_count":conflict,
            "duplicate_execution_add_count":duplicate,
            "missing_identity_count":missing,
            "complete_history_verified":False,
            "strategy_ledger_reconciled":False,
            "execution_authorized":False}
