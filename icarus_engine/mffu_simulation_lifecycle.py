"""Deterministic synthetic MFFU lifecycle reference model.

Not an adapter: no network, broker API, credentials, engine attachment or
automatic price matching. Every fill is an explicit test fixture. This model
is for lifecycle/replay qualification, not a guarantee of NinjaTrader semantics.
"""
from copy import deepcopy
import math


class SimulationLifecycle:
    def __init__(self):
        self._orders = {}
        self._fills = {}
        self._positions = {}
        self._events = []
        self._pairs = {}
        self._protected = set()

    @staticmethod
    def _label(value):
        if not isinstance(value, str) or not value.strip() or len(value) > 128:
            raise ValueError("invalid synthetic identifier")
        return value

    @staticmethod
    def _qty(value):
        if type(value) is not int or not 0 < value <= 100000:
            raise ValueError("invalid quantity")
        return value

    @staticmethod
    def _price(value):
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 < value < 1e12:
            raise ValueError("invalid synthetic price")
        return float(value)

    @staticmethod
    def _working(order):
        return order["state"] in {"WORKING", "PART_FILLED"}

    def _get(self, id):
        if id not in self._orders:
            raise ValueError("unknown synthetic order")
        return self._orders[id]

    def _insert(self, id, instrument, side, quantity, kind="ENTRY", price=None):
        order = {"id": id, "instrument": instrument, "side": side, "quantity": quantity,
                 "filled": 0, "state": "WORKING", "kind": kind, "price": price}
        self._orders[id] = order
        return order

    def _log(self, method, *args):
        self._events.append({"method": method, "args": list(args)})

    def submit(self, id, instrument, side, quantity):
        self._label(id); self._label(instrument); self._qty(quantity)
        if side not in ("BUY", "SELL"):
            raise ValueError("invalid synthetic side")
        if id in self._orders:
            # Compare original request rather than the amended order.
            original = next((e["args"] for e in self._events
                             if e["method"] == "submit" and e["args"][0] == id), None)
            if original != [id, instrument, side, quantity]:
                raise ValueError("order ID conflict")
            return deepcopy(self._orders[id])
        order = self._insert(id, instrument, side, quantity)
        self._log("submit", id, instrument, side, quantity)
        return deepcopy(order)

    def fill(self, id, fill_id, quantity, price):
        order = self._get(id); self._label(fill_id); self._qty(quantity); price = self._price(price)
        identity = (id, quantity, price)
        if fill_id in self._fills:
            if self._fills[fill_id] != identity:
                raise ValueError("fill ID conflict")
            return deepcopy(order)
        if not self._working(order) or order["filled"] + quantity > order["quantity"]:
            raise ValueError("not working or overfill")
        sign = 1 if order["side"] == "BUY" else -1
        prior = self._positions.get(order["instrument"], 0)
        if order["kind"] != "ENTRY" and (prior * sign >= 0 or abs(prior) < quantity):
            raise ValueError("synthetic reduction would reverse position")
        pair = self._pairs.get(id)
        sibling = self._orders[pair] if pair else None
        if sibling and (not self._working(sibling) or sibling["quantity"] - sibling["filled"] < quantity):
            raise ValueError("protective sibling inconsistent")
        order["filled"] += quantity
        order["state"] = "FILLED" if order["filled"] == order["quantity"] else "PART_FILLED"
        self._fills[fill_id] = identity
        position = prior + sign * quantity
        if position:
            self._positions[order["instrument"]] = position
        else:
            self._positions.pop(order["instrument"], None)
        if sibling:
            sibling["quantity"] -= quantity
            if sibling["quantity"] == sibling["filled"]:
                sibling["state"] = "CANCELLED"
        self._log("fill", id, fill_id, quantity, price)
        return deepcopy(order)

    def cancel(self, id):
        order = self._get(id)
        if order["state"] == "CANCELLED":
            return deepcopy(order)
        if not self._working(order):
            raise ValueError("terminal order")
        order["state"] = "CANCELLED"
        sibling = self._orders.get(self._pairs.get(id))
        if sibling and self._working(sibling):
            sibling["state"] = "CANCELLED"
        self._log("cancel", id)
        return deepcopy(order)

    def replace(self, id, quantity):
        order = self._get(id); self._qty(quantity)
        if not self._working(order) or order["kind"] != "ENTRY" or quantity <= order["filled"]:
            raise ValueError("invalid synthetic replacement")
        order["quantity"] = quantity
        self._log("replace", id, quantity)
        return deepcopy(order)

    def protect(self, parent, stop, target, stop_price, target_price):
        entry = self._get(parent)
        self._label(stop); self._label(target)
        stop_price = self._price(stop_price); target_price = self._price(target_price)
        if (entry["kind"] != "ENTRY" or entry["state"] != "FILLED" or parent in self._protected
                or stop == target or stop in self._orders or target in self._orders):
            raise ValueError("invalid protective pair")
        position = self._positions.get(entry["instrument"], 0)
        sign = 1 if entry["side"] == "BUY" else -1
        if position * sign <= 0 or abs(position) != entry["filled"]:
            raise ValueError("ambiguous protective exposure")
        if any(self._working(o) and o["instrument"] == entry["instrument"] for o in self._orders.values()):
            raise ValueError("other working exposure exists")
        if (stop_price >= target_price if sign == 1 else stop_price <= target_price):
            raise ValueError("inverted protection")
        side = "SELL" if sign == 1 else "BUY"
        self._insert(stop, entry["instrument"], side, abs(position), "STOP", stop_price)
        self._insert(target, entry["instrument"], side, abs(position), "TARGET", target_price)
        self._pairs.update({stop: target, target: stop})
        self._protected.add(parent)
        self._log("protect", parent, stop, target, stop_price, target_price)

    def flatten(self):
        # Cancellation is synthetic, not a broker acknowledgment. Explicit
        # fixture fills remain required to reduce each remaining position.
        prefix = "synthetic-flatten-" + str(len(self._events)) + "-"
        exits = [(prefix + str(i), instrument, "SELL" if q > 0 else "BUY", abs(q))
                 for i, (instrument, q) in enumerate(sorted(self._positions.items()))]
        if any(id in self._orders for id, *_ in exits):
            raise ValueError("flatten ID collision")
        for order in self._orders.values():
            if self._working(order):
                order["state"] = "CANCELLED"
        result = [deepcopy(self._insert(*args, kind="FLATTEN")) for args in exits]
        self._log("flatten")
        return result

    def snapshot(self):
        return {"orders": deepcopy(self._orders), "positions": dict(self._positions),
                "execution_authorized": False, "synthetic_only": True}

    def events(self):
        return deepcopy(self._events)

    @classmethod
    def replay(cls, events):
        result = cls()
        for event in events:
            if (not isinstance(event, dict) or set(event) != {"method", "args"}
                    or event["method"] not in {"submit","fill","cancel","replace","protect","flatten"}
                    or not isinstance(event["args"], list)):
                raise ValueError("invalid simulation event")
            getattr(result, event["method"])(*event["args"])
        return result

    def reconcile(self, observed_positions):
        if not isinstance(observed_positions, dict) or any(
                not isinstance(k,str) or type(v) is not int for k,v in observed_positions.items()):
            raise ValueError("invalid synthetic position snapshot")
        expected = self._positions
        differences = {k: observed_positions.get(k,0)-expected.get(k,0)
                       for k in sorted(set(expected)|set(observed_positions))
                       if observed_positions.get(k,0)!=expected.get(k,0)}
        return {"matches": not differences, "differences": differences,
                "synthetic_only": True, "execution_authorized": False}
