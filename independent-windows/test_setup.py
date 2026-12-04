import importlib.util
import pathlib
import unittest
import tempfile
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("independent_setup", pathlib.Path(__file__).with_name("setup.py"))
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)

class IndependentSetupTests(unittest.TestCase):
    def test_environment_removes_ambient_broker_credentials(self):
        env = s.environment(pathlib.Path("state"), {"PATH":"test", "ICARUS_HOME":"other", "MFFU_TOKEN":"x", "ALPACA_API_KEY":"x", "DATABENTO_API_KEY":"x", "PYTHONPATH":"x", "APCA_API_KEY_ID":"x"})
        self.assertEqual(env["ICARUS_FEED"],"yahoo")
        self.assertEqual(env["PATH"],"test")
        self.assertNotIn("MFFU_TOKEN",env)
        self.assertNotIn("ALPACA_API_KEY",env)
        self.assertNotIn("APCA_API_KEY_ID",env)
        self.assertNotIn("DATABENTO_API_KEY",env)
        self.assertNotIn("PYTHONPATH",env)
    def test_launch_only_paper(self):
        args = s.launch_args(pathlib.Path("state"), "secret", False)
        self.assertIn("--no-downloads", args)
        self.assertNotIn("--bridge",args)
        self.assertEqual(args[args.index("--assets")+1],"NQ,ES,YM,GC,SI,BTC")
        full=s.launch_args(pathlib.Path("state"),"secret",True)
        self.assertEqual(len(full[full.index("--assets")+1].split(",")),35)
    def test_existing_unmarked_state_refused(self):
        with tempfile.TemporaryDirectory() as t:
            p=pathlib.Path(t)
            (p/"private.db").write_bytes(b"keep")
            with self.assertRaises(RuntimeError): s.own_root(p,True)
            self.assertEqual((p/"private.db").read_bytes(),b"keep")
    def test_token_persists(self):
        with tempfile.TemporaryDirectory() as t:
            p=pathlib.Path(t)
            s.own_root(p,True)
            self.assertEqual(s.token(p),s.token(p))
            self.assertGreaterEqual(len(s.token(p)),32)
    def test_owner_input_verification(self):
        s.check_owner({"permissions":{"can_write":True}},{"effective":{"tp1_pts":100},"chart":{"timeframe":"20"}})
        with self.assertRaises(RuntimeError):
            s.check_owner({"permissions":{"can_write":False}},{"effective":{"tp1_pts":100},"chart":{"timeframe":"20"}})
        with self.assertRaises(RuntimeError):
            s.check_owner({"permissions":{"can_write":True}},{"effective":{},"chart":{}})
if __name__=="__main__":unittest.main()
