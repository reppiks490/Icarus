"""Offline Journal behavior against fresh SQLite DBs, without runtime startup.

AST extraction executes the actual Journal and _clean definitions plus the actual
stdlib-only workspace_performance module. This bounds coverage to Journal; it
does not verify runtime imports, Portfolio integration or publisher scheduling.
"""
import ast
import collections
import copy
import importlib.util
import json
import math
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import types
import unittest
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_NAME = "journal_dashboard_cache_fixture"
package = types.ModuleType(PACKAGE_NAME)
package.__path__ = []
sys.modules[PACKAGE_NAME] = package
support_path = ROOT / "icarus_engine" / "workspace_performance.py"
spec = importlib.util.spec_from_file_location(PACKAGE_NAME + ".workspace_performance", support_path)
assert spec is not None and spec.loader is not None
support_module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = support_module
spec.loader.exec_module(support_module)

clock = types.SimpleNamespace(value=1_800_000_000)
clock.time = lambda: clock.value
source_path = ROOT / "icarus_engine" / "runtime.py"
tree = ast.parse(source_path.read_bytes(), filename=str(source_path))
nodes: list[ast.stmt] = [ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0)]
nodes += [node for node in tree.body
          if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in ("_clean", "Journal")]
extracted = ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[]))
scope: dict[str, Any] = dict(__name__=PACKAGE_NAME + ".runtime", __package__=PACKAGE_NAME,
             collections=collections, copy=copy, json=json, math=math,
             sqlite3=sqlite3, threading=threading, time=clock)
exec(compile(extracted, str(source_path), "exec"), scope)
Journal = scope["Journal"]


class CacheChecks(unittest.TestCase):
    def setUp(self):
        clock.value = 1_800_000_000
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.path = Path(self.temp_dir.name) / 'journal.sqlite3'
        self.assertFalse(self.path.exists(), 'fixture must be a new database')
        self.j = Journal(str(self.path))
        self.other = None
        self.sql = []
        self.j.con.set_trace_callback(self.sql.append)

    def tearDown(self):
        if self.other is not None:
            self.other.close()
        self.j.close()

    def insert(self, profit=10, con=None, key='first', exit_ts=None):
        con = con or self.j.con
        exit_ts = exit_ts or clock.value - 2
        con.execute('INSERT INTO trades (symbol,entry_id,direction,qty,entry_price,entry_ts,exit_price,exit_ts,exit_comment,profit,live,piece,run_id,lot_id,entry_qty,bars) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    ('ES', key, 1, 1, 100, exit_ts - 60, 110, exit_ts, 'close', profit, 1, 0, 1, 1, 1, 1))

    def publish(self, **kwargs):
        self.assertTrue(self.j.publish_dashboard_views(**kwargs))
        return self.j.closed_paper_profit(nonblocking=True)

    def scans(self):
        return len([q for q in self.sql if q.lstrip().upper().startswith('SELECT ') and 'FROM TRADES' in q.upper()])

    def test_same_connection_trade_insert_update_delete(self):
        self.insert()
        self.j.con.commit()
        self.assertEqual(self.publish()['realized_pnl'], 10)
        self.j.con.execute('UPDATE trades SET profit=25')
        self.j.con.commit()
        self.assertEqual(self.publish()['realized_pnl'], 25)
        self.j.con.execute('DELETE FROM trades')
        self.j.con.commit()
        self.assertEqual(self.publish()['realized_pnl'], 0)

    def test_unrelated_local_log_equity_writes_reuse_closed_without_scan(self):
        self.insert()
        self.j.con.commit()
        self.publish()
        before = self.scans()
        self.j.log('INFO', 'offline fixture')
        self.j.add_equity(123)
        result = self.publish()
        self.assertEqual(self.scans(), before)
        self.assertEqual(result['realized_pnl'], 10)
        self.assertEqual(self.j._dashboard_views['equity'][-1]['equity'], 123)

    def test_external_trade_and_unrelated_write_invalidate_by_data_version(self):
        self.insert()
        self.j.con.commit()
        self.publish()
        self.other = sqlite3.connect(self.path)
        before = self.scans()
        self.other.execute('UPDATE trades SET profit=35')
        self.other.commit()
        self.assertEqual(self.publish()['realized_pnl'], 35)
        self.assertGreater(self.scans(), before)
        before = self.scans()
        self.other.execute("INSERT INTO log VALUES (?, 'INFO', 'external', 1)", (clock.value,))
        self.other.commit()
        self.assertEqual(self.publish()['realized_pnl'], 35)
        self.assertGreater(self.scans(), before)  # conservative external-write fallback

    def test_rollback_restores_trade_revision_and_invalidates_uncommitted_cache(self):
        self.insert()
        self.j.con.commit()
        self.publish()
        self.j.con.execute('UPDATE trades SET profit=99')
        self.assertEqual(self.publish()['realized_pnl'], 99)
        self.j.con.rollback()
        self.assertEqual(self.publish()['realized_pnl'], 10)

    def test_future_trade_is_retried_when_clock_reaches_exit(self):
        self.insert(exit_ts=clock.value + 10)
        self.j.con.commit()
        self.assertEqual(self.publish()['reason'], 'INVALID_PERSISTED_TRADE')
        clock.value += 11
        self.assertEqual(self.publish()['realized_pnl'], 10)

    def test_historical_read_fails_closed_and_clock_rollback_revalidates(self):
        self.insert()
        self.j.con.commit()
        self.publish()
        result = self.j.closed_paper_profit(as_of_ts=clock.value - 10, nonblocking=True)
        self.assertEqual(result['reason'], 'JOURNAL_VIEW_IN_FUTURE')
        self.assertIsNone(result['realized_pnl'])
        clock.value -= 10
        self.assertEqual(self.publish()['reason'], 'INVALID_PERSISTED_TRADE')

    def test_expiry_and_close_remain_fail_closed(self):
        clock.value += 91
        self.assertEqual(self.j.closed_paper_profit(nonblocking=True)['reason'], 'JOURNAL_VIEW_STALE')
        self.publish()
        self.j.close()
        self.assertEqual(self.j.closed_paper_profit(nonblocking=True)['reason'], 'JOURNAL_CLOSED')
        self.assertFalse(self.j.publish_dashboard_views())

    def test_since_ts_changes_equity_but_reuses_closed(self):
        self.insert()
        self.j.con.commit()
        self.j.add_equity(1)
        self.publish(since_ts=clock.value - 1)
        before = self.scans()
        self.publish(since_ts=clock.value + 1)
        self.assertEqual(self.scans(), before)
        self.assertEqual(self.j._dashboard_views['equity'], [])

    def test_connection_local_trigger_names_allow_second_journal_and_reopen(self):
        self.insert()
        self.j.con.commit()
        self.publish()
        second = Journal(str(self.path))
        try:
            second.con.execute('UPDATE trades SET profit=45')
            second.con.commit()
            self.assertEqual(self.publish()['realized_pnl'], 45)
        finally:
            second.close()
        self.j.close()
        self.j = Journal(str(self.path))
        self.j.con.execute('UPDATE trades SET profit=55')
        self.j.con.commit()
        self.assertEqual(self.publish()['realized_pnl'], 55)

    def test_invalid_ledger_retries_instead_of_reusing_error(self):
        self.insert()
        self.j.con.execute("UPDATE trades SET qty='bad'")
        self.j.con.commit()
        self.assertEqual(self.publish()['reason'], 'INVALID_PERSISTED_TRADE')
        before = self.scans()
        self.publish()
        self.assertGreater(self.scans(), before)
        self.j.con.execute('UPDATE trades SET qty=1')
        self.j.con.commit()
        self.assertEqual(self.publish()['realized_pnl'], 10)

    def replace_table(self, rename=False):
        self.insert()
        self.j.con.commit()
        self.assertEqual(self.publish()['realized_pnl'], 10)
        ddl = self.j.con.execute("SELECT sql FROM main.sqlite_master WHERE type='table' AND name='trades'").fetchone()[0]
        if rename:
            self.j.con.execute('ALTER TABLE trades RENAME TO old_trades')
        else:
            self.j.con.execute('DROP TABLE trades')
        self.j.con.execute(ddl)
        self.j.con.commit()
        self.assertEqual(self.publish()['realized_pnl'], 0)
        self.insert(profit=77, key='replacement')
        self.j.con.commit()
        cached = self.publish()
        direct = self.j.closed_paper_profit(as_of_ts=clock.value)
        self.assertEqual(direct['realized_pnl'], 77)
        self.assertEqual(cached['realized_pnl'], 77, 'replacement-table writes must invalidate closed cache')
        self.assertFalse(cached['view_stale'])
        before = self.scans()
        self.j.log('INFO', 'replacement cache stays reusable')
        self.assertEqual(self.publish()['realized_pnl'], 77)
        self.assertEqual(self.scans(), before)

    def test_drop_recreate_trades_keeps_cache_fresh(self):
        self.replace_table()

    def test_rename_recreate_trades_keeps_cache_fresh(self):
        self.replace_table(rename=True)

    def test_schema_rollback_restores_trigger_tracking(self):
        self.insert()
        self.j.con.commit()
        for rename in (False, True):
            with self.subTest(rename=rename):
                original = self.publish()['realized_pnl']
                ddl = self.j.con.execute("SELECT sql FROM main.sqlite_master WHERE type='table' AND name='trades'").fetchone()[0]
                self.j.con.execute('BEGIN')
                if rename:
                    self.j.con.execute('ALTER TABLE trades RENAME TO old_trades')
                else:
                    self.j.con.execute('DROP TABLE trades')
                self.j.con.execute(ddl)
                self.assertEqual(self.publish()['realized_pnl'], 0)
                self.insert(profit=77, key='rolled-back replacement')
                self.assertEqual(self.publish()['realized_pnl'], 77)
                self.j.con.rollback()
                self.assertEqual(self.publish()['realized_pnl'], original)
                self.j.con.execute('UPDATE trades SET profit=65')
                self.j.con.commit()
                self.assertEqual(self.publish()['realized_pnl'], 65)

    def check_reused_schema_cookie_after_rollback(self, rename):
        self.insert()
        self.j.con.commit()
        self.publish()
        published_revision = self.j._dashboard_views['trade_revision']
        ddl = self.j.con.execute("SELECT sql FROM main.sqlite_master WHERE type='table' AND name='trades'").fetchone()[0]
        for attempt in range(2):
            self.j.con.execute('BEGIN')
            if rename:
                self.j.con.execute('ALTER TABLE trades RENAME TO old_trades')
            else:
                self.j.con.execute('DROP TABLE trades')
            self.j.con.execute(ddl)
            if attempt == 0:
                self.assertEqual(self.publish()['realized_pnl'], 0)
                published_revision = self.j._dashboard_views['trade_revision']
                self.assertTrue(self.j.con.in_transaction, 'publication must not commit caller DDL')
                self.j.con.rollback()
                # No publication between rollback and retry: schema cookies repeat.
            else:
                self.j.con.commit()
                before = self.scans()
                self.assertEqual(self.publish()['realized_pnl'], 0)
                self.assertEqual(self.j._dashboard_views['trade_revision'], published_revision)
                self.assertGreater(self.scans(), before, 'repaired bindings must force a closed-cache reread')
        bindings = self.j.con.execute(
            "SELECT name, tbl_name FROM sqlite_temp_master WHERE type='trigger' AND name IN "
            "('dashboard_trade_INSERT','dashboard_trade_UPDATE','dashboard_trade_DELETE')").fetchall()
        self.assertEqual(set(bindings), {(f'dashboard_trade_{op}', 'trades') for op in ('INSERT', 'UPDATE', 'DELETE')})
        self.insert(profit=77, key='replacement-after-rollback')
        self.j.con.commit()
        cached = self.publish()
        self.assertEqual(cached['realized_pnl'], 77)
        self.assertEqual(self.j.closed_paper_profit(as_of_ts=clock.value)['realized_pnl'], 77)
        self.assertFalse(cached['view_stale'])
        before = self.scans()
        self.j.log('INFO', 'ABA repair preserves cache reuse')
        self.j.add_equity(123)
        self.assertEqual(self.publish()['realized_pnl'], 77)
        self.assertEqual(self.scans(), before)

    def test_drop_recreate_schema_cookie_reused_after_rollback(self):
        self.check_reused_schema_cookie_after_rollback(rename=False)

    def test_rename_recreate_schema_cookie_reused_after_rollback(self):
        self.check_reused_schema_cookie_after_rollback(rename=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
