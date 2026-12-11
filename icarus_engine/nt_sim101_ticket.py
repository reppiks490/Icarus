"""Desktop ticket for the local NinjaTrader Sim101 route."""
from __future__ import annotations

import json
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from threading import Thread
from uuid import uuid4

from .nt_sim101 import ACCOUNT, REQUEST_ID, instrument_name, normalize_price


def call_cli(args: list[str]) -> dict:
    """Run the installed route in an isolated child and return its structured receipt."""
    completed = subprocess.run(
        [sys.executable, "-m", "icarus_engine.nt_sim101", *args],
        cwd=Path(__file__).resolve().parent.parent,
        capture_output=True, text=True, encoding="utf-8", timeout=60, check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        reply = json.loads(completed.stdout)
    except ValueError as exc:
        raise RuntimeError("The order route returned no readable receipt.") from exc
    if (not isinstance(reply, dict) or type(reply.get("ok")) is not bool
            or reply.get("account") != ACCOUNT or reply.get("action") != args[0]
            or (reply["ok"] and completed.returncode != 0)):
        raise RuntimeError("The order route returned an inconsistent receipt.")
    return reply


def describe(reply: dict) -> str:
    action = reply["action"]
    details = []
    if reply.get("request_id"):
        details.append(f"Request ID: {reply['request_id']}")
    if reply.get("order_id"):
        details.append(f"NinjaTrader order ID: {reply['order_id']}")
    if action in {"place", "cancel"}:
        label = "Order" if action == "place" else "Cancel request"
        field = "dispatch" if action == "place" else "cancel_dispatch"
        dispatch = reply.get(field)
        if dispatch == "sent":
            details.append(f"{label} sent to NinjaTrader. Check order status for the outcome.")
        elif dispatch == "not_sent":
            details.append(f"{label} was not sent.")
        elif dispatch == "id_conflict":
            details.append("NinjaTrader already used this order ID. The new order was not sent.")
        else:
            details.append(f"{label} dispatch is unconfirmed. Check status using the same request ID.")
    if action == "status" and reply["ok"]:
        if reply.get("observed") is True and reply.get("broker_state"):
            details.append(f"NinjaTrader order state: {reply['broker_state']}")
            if reply.get("filled") is not None:
                details.append(f"Filled: {reply['filled']}")
            if reply.get("filled") and reply.get("avg_fill_price") is not None:
                details.append(f"Average fill price: {reply['avg_fill_price']}")
        else:
            details.append("NinjaTrader has not reported this order. Check its Orders tab before creating a new ticket.")
    if action == "preflight" and reply["ok"]:
        details.append("Connected to the local NinjaTrader ATI.")
    if reply["ok"] and action in {"position", "status"} and reply.get("position") is not None:
        details.append(f"Sim101 market position ({reply.get('instrument', '')}): {reply['position']}")
    if reply.get("error"):
        details.append(str(reply["error"]))
    elif not reply["ok"]:
        details.append(str(reply.get("message") or "The request did not succeed."))
    return "\n".join(details)


class Ticket:
    def __init__(self, root, *, run=call_cli, confirm=None):
        import tkinter as tk
        from tkinter import messagebox, ttk

        self.root = root
        self.run = run
        self.confirm = confirm or (lambda title, text: messagebox.askyesno(
            title, text, parent=root, default=messagebox.NO))
        self.busy = False
        self.locked = False
        self.answers = Queue()
        self.instrument = tk.StringVar(root)
        self.side = tk.StringVar(root, value="BUY")
        self.price = tk.StringVar(root)
        self.request = tk.StringVar(root, value=uuid4().hex)
        self.lookup = tk.StringVar(root, value=self.request.get())
        self.result = tk.StringVar(root, value="Choose Check connection to inspect the local NinjaTrader interface.")
        root.title("ICARUS | NinjaTrader practice ticket")
        frame = ttk.Frame(root, padding=18)
        frame.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        frame.columnconfigure(1, weight=1)
        ttk.Label(frame, text="NinjaTrader practice order", font=("Segoe UI", 15, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(frame, text=f"{ACCOUNT}   ·   1 contract   ·   Limit   ·   DAY").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(3, 10))
        self.preflight = ttk.Button(frame, text="Check connection", command=lambda: self.start(["preflight"]))
        self.preflight.grid(row=2, column=0, columnspan=2, sticky="w")
        self.contract_input = ttk.Entry(frame, textvariable=self.instrument)
        self.side_input = ttk.Combobox(frame, textvariable=self.side, values=("BUY", "SELL"), state="readonly")
        self.price_input = ttk.Entry(frame, textvariable=self.price)
        self.id_field = ttk.Entry(frame, textvariable=self.request, state="readonly", width=35)
        for row, (label, widget) in enumerate((
            ("Contract (e.g. MES 03-27)", self.contract_input),
            ("Side", self.side_input), ("Limit price", self.price_input), ("Ticket request ID", self.id_field),
        ), start=3):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=3, padx=(0, 12))
            widget.grid(row=row, column=1, columnspan=2, sticky="ew", pady=3)
        self.place = ttk.Button(frame, text="Review order…", command=self.review_order)
        self.place.grid(row=7, column=1, sticky="ew", pady=7)
        self.new = ttk.Button(frame, text="New ticket", command=self.new_ticket)
        self.new.grid(row=7, column=2, sticky="ew", padx=(5, 0))
        ttk.Separator(frame).grid(row=8, column=0, columnspan=3, sticky="ew", pady=8)
        ttk.Label(frame, text="Look up request ID").grid(row=9, column=0, sticky="w")
        self.lookup_input = ttk.Entry(frame, textvariable=self.lookup, width=35)
        self.lookup_input.grid(row=9, column=1, columnspan=2, sticky="ew")
        self.status = ttk.Button(frame, text="Check order status", command=lambda: self.lookup_order("status"))
        self.cancel = ttk.Button(frame, text="Review cancellation…", command=lambda: self.lookup_order("cancel"))
        self.status.grid(row=10, column=1, sticky="ew", pady=6)
        self.cancel.grid(row=10, column=2, sticky="ew", padx=(5, 0))
        self.position = ttk.Button(frame, text="Check contract position", command=self.check_position)
        self.position.grid(row=11, column=0, columnspan=3, sticky="w")
        ttk.Label(frame, textvariable=self.result, wraplength=540, justify="left").grid(
            row=12, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        self.buttons = [self.preflight, self.place, self.new, self.status, self.cancel, self.position]
        root.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        if self.busy:
            self.result.set("Waiting for the active request. Closing this window cannot cancel an order.")
        else:
            self.root.destroy()

    def controls(self):
        for btn in self.buttons:
            btn.configure(state="disabled" if self.busy else "normal")
        for widget in (self.contract_input, self.price_input):
            widget.configure(state="disabled" if self.busy or self.locked else "normal")
        self.side_input.configure(state="disabled" if self.busy or self.locked else "readonly")
        self.lookup_input.configure(state="disabled" if self.busy else "normal")

    def new_ticket(self):
        if self.busy:
            return
        if self.locked and not self.confirm("Start another ticket?",
                f"The previous order uses request ID {self.request.get()}.\n\n"
                "A new ticket creates a separate order identity. Continue?"):
            return
        self.locked = False
        self.request.set(uuid4().hex)
        self.price.set("")
        self.controls()
        self.result.set("New ticket. The lookup field keeps the previous request ID.")

    def review_order(self):
        if self.busy:
            return
        try:
            contract = instrument_name(self.instrument.get().strip().upper())
            price = normalize_price(self.price.get().strip())
        except ValueError as exc:
            self.result.set(str(exc))
            return
        key, side = self.request.get(), self.side.get()
        if side not in {"BUY", "SELL"}:
            self.result.set("Choose BUY or SELL.")
            return
        if not self.confirm("Submit to NinjaTrader Sim101?",
                f"{ACCOUNT}\n{side} 1 {contract}\nLIMIT {price}   DAY\nRequest ID {key}\n\nSubmit this order?"):
            return
        self.instrument.set(contract)
        self.price.set(price)
        self.lookup.set(key)
        self.locked = True
        self.start(["place", "--request-id", key, "--instrument", contract,
                    "--side", side, "--limit-price", price, "--submit"])

    def lookup_order(self, action):
        if self.busy:
            return
        key = self.lookup.get().strip()
        if not REQUEST_ID.fullmatch(key):
            self.result.set("Enter the request ID from the ticket you want to check.")
            return
        if action == "cancel":
            self.start(["status", "--request-id", key], review_cancel=key)
        else:
            self.start(["status", "--request-id", key])

    def check_position(self):
        if self.busy:
            return
        try:
            contract = instrument_name(self.instrument.get().strip().upper())
        except ValueError as exc:
            self.result.set(str(exc))
            return
        self.start(["position", "--instrument", contract])

    def start(self, args, *, review_cancel=None):
        if self.busy:
            return
        self.busy = True
        self.controls()
        self.result.set(f"Waiting for {ACCOUNT} · {args[0]}…")

        def worker():
            reply = {}
            try:
                reply = self.run(args)
                text = describe(reply)
            except Exception as exc:
                text = f"Request failed: {exc}"
                if args[0] in {"place", "cancel"}:
                    text += "\nDispatch is unconfirmed. Check status with the same request ID."
            self.answers.put((text, reply, review_cancel))

        Thread(target=worker, daemon=True).start()
        self.root.after(60, self.poll)

    def poll(self):
        try:
            text, reply, key = self.answers.get_nowait()
        except Empty:
            self.root.after(60, self.poll)
            return
        self.busy = False
        self.controls()
        self.result.set(text)
        if key and reply.get("ok") is True and reply.get("observed") is True:
            state = reply.get("broker_state")
            if state not in {"Accepted", "Working", "PartFilled", "Submitted", "TriggerPending"}:
                return
            if self.confirm("Request cancellation on Sim101?",
                    f"{ACCOUNT}\n{reply.get('side')} 1 {reply.get('instrument')}\n"
                    f"LIMIT {reply.get('limit_price')}   DAY\nState: {state}\n"
                    f"Request ID {key}\n\nRequest cancellation?"):
                self.start(["cancel", "--request-id", key, "--submit"])


def main():
    import tkinter as tk

    root = tk.Tk()
    Ticket(root)
    root.mainloop()


if __name__ == "__main__":
    main()
