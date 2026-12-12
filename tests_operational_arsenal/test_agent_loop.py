"""Constrained planning loop drives real owned application via durable workflow runner."""
from datetime import datetime, timedelta, timezone
from threading import Thread
import pytest

from icarus_operational_arsenal.__main__ import manifest, workflow
from icarus_operational_arsenal.contracts import Grant, ScopeDenied
from icarus_operational_arsenal.fixture_app import make_fixture_server
from icarus_operational_arsenal.adapters import HttpApplicationAdapter
from icarus_operational_arsenal.runner import WorkflowRunner
from icarus_operational_arsenal.journal import OperationJournal
from icarus_operational_arsenal.agent_loop import OperationalAgent, AgentProtocolError


class ScriptedModel:
    def __init__(self, choices): self.choices=iter(choices)
    def next_action(self, context): return next(self.choices)


@pytest.fixture
def configured(tmp_path):
    server=make_fixture_server(tmp_path/'app.sqlite',api_key='k')
    thread=Thread(target=server.serve_forever,daemon=True)
    thread.start()
    endpoint=f'http://127.0.0.1:{server.server_port}'
    scope=Grant('agent-test',frozenset(manifest()['operations']),endpoint,
                (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),16,True)
    runner=WorkflowRunner(OperationJournal(tmp_path/'agent.sqlite'),HttpApplicationAdapter(endpoint,'k',manifest()),scope)
    try:yield runner
    finally:
        runner.journal.close();server.shutdown();server.server_close();thread.join(timeout=3)


def test_model_selected_tool_executes_real_application_and_returns_result(configured):
    agent=OperationalAgent(configured,max_rounds=3)
    model=ScriptedModel([
        {'action':'run_workflow','workflow':workflow(),'inputs':{'name':'Agent-owned project','content':'my output'}},
        {'action':'finish','mission_id':'agent-job:1','summary':'Project and output ready'}
    ])
    result=agent.run('agent-job','create configured application artifact',model)
    assert result['state']=='succeeded'
    assert result['result']['outputs']['output']['content']=='MY OUTPUT'
    assert result['completed_missions']==['agent-job:1']
    assert len(configured.journal.list_steps('agent-job:1'))==4


def test_hallucinated_model_finish_cannot_claim_success(configured):
    agent=OperationalAgent(configured,max_rounds=2)
    with pytest.raises(AgentProtocolError, match='verified'):
        agent.run('empty','I did it',ScriptedModel([{'action':'finish','mission_id':'empty:1','summary':'All done'}]))
    assert configured.journal.list_steps('empty:1')==[]


def test_model_cannot_expand_grant_by_proposing_new_capability(configured):
    malicious=workflow()
    malicious['steps'][0]['capability']='broker.order.place'
    with pytest.raises(ScopeDenied):
        OperationalAgent(configured,max_rounds=2).run('unauthorized','create order',ScriptedModel([
            {'action':'run_workflow','workflow':malicious,'inputs':{'name':'A','content':'B'}}
        ]))
    assert configured.journal.list_steps('unauthorized:1')==[]


def test_unbounded_model_calling_terminates_at_fixed_budget(configured):
    agent=OperationalAgent(configured,max_rounds=2)
    choices=ScriptedModel([
        {'action':'run_workflow','workflow':workflow(),'inputs':{'name':'One','content':'A'}},
        {'action':'run_workflow','workflow':workflow(),'inputs':{'name':'Two','content':'B'}},
        {'action':'finish','mission_id':'limit:2','summary':'Should not be reached'}
    ])
    with pytest.raises(AgentProtocolError,match='round budget'):
        agent.run('limit','do many things',choices)
    assert len(configured.journal.list_steps('limit:1'))==4
    assert len(configured.journal.list_steps('limit:2'))==4


def test_bad_model_operation_is_rejected_without_side_effect(configured):
    choices=ScriptedModel([{'action':'shell','command':'curl https://unexpected.test'}])
    with pytest.raises(AgentProtocolError,match='unsupported'):
        OperationalAgent(configured,max_rounds=2).run('unsafe','exec arbitrary script',choices)
    assert configured.journal.list_steps('unsafe:1')==[]
