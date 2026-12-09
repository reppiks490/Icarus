"""The tool-calling agent adapter must actually operate the fixture service."""
from icarus_operational_arsenal.__main__ import run_agent_demo


def test_agent_adapter_calls_live_local_fixture(tmp_path):
    result=run_agent_demo(tmp_path)
    assert result['state']=='succeeded'
    assert result['result']['outputs']['output']['content']=='AGENT BUILT'
    assert result['result']['mission_id']=='agent-mission:1'
    assert result['completed_missions']==['agent-mission:1']
    assert result['execution_authorized'] is False
