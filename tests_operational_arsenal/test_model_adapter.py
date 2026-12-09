"""Local OpenAI-compatible decision transport drives an actual owned fixture workflow."""
import json
import threading
from datetime import datetime,timezone,timedelta
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

import pytest

from icarus_operational_arsenal.model_client import LocalChatCompletionsBackend, ModelTransportError
from icarus_operational_arsenal.agent_loop import OperationalAgent, AgentProtocolError
from icarus_operational_arsenal.__main__ import manifest,workflow
from icarus_operational_arsenal.contracts import Grant
from icarus_operational_arsenal.adapters import HttpApplicationAdapter
from icarus_operational_arsenal.journal import OperationJournal
from icarus_operational_arsenal.runner import WorkflowRunner
from icarus_operational_arsenal.fixture_app import make_fixture_server


@pytest.fixture
def model_server():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            if self.path!='/v1/chat/completions':
                self.send_error(404);return
            n=int(self.headers['Content-Length'])
            payload=json.loads(self.rfile.read(n))
            context=json.loads(payload['messages'][-1]['content'])
            if context['prior_results']:
                decision={'action':'finish','mission_id':context['prior_results'][0]['mission_id'], 'summary':'Verified finished job'}
            else:
                decision={'action':'run_workflow','workflow':workflow(),'inputs':{'name':'Owned Model','content':'model operated this'}}
            raw=json.dumps({'choices':[{'message':{'role':'assistant','content':json.dumps(decision)}}]}).encode()
            self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
    try:yield f'http://127.0.0.1:{server.server_port}'
    finally:server.shutdown();server.server_close();t.join(timeout=3)


def test_model_decision_transport_completes_actual_owned_application(tmp_path,model_server):
    server=make_fixture_server(tmp_path/'target.sqlite',api_key='k')
    th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
    endpoint=f'http://127.0.0.1:{server.server_port}'
    g=Grant('model-owner',frozenset(manifest()['operations']),endpoint,
            (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),10,True)
    runner=WorkflowRunner(OperationJournal(tmp_path/'journal.sqlite'),HttpApplicationAdapter(endpoint,'k',manifest()),g)
    try:
        backend=LocalChatCompletionsBackend(model_server,model='locally-configured-model')
        result=OperationalAgent(runner,max_rounds=3).run('model-bridge','Build and verify a project',backend)
        assert result['state']=='succeeded'
        assert result['result']['outputs']['output']['content']=='MODEL OPERATED THIS'
        assert len(runner.journal.list_steps('model-bridge:1'))==4
    finally:runner.journal.close();server.shutdown();server.server_close();th.join(timeout=3)


def test_remote_model_target_is_rejected():
    with pytest.raises(ValueError, match='loopback'):
        LocalChatCompletionsBackend('https://outside.example',model='not-permitted')


def test_model_response_decodes_json_object_without_executing_it(model_server):
    backend=LocalChatCompletionsBackend(model_server,model='fixture')
    result=backend.next_action({'prior_results':[],'objective':'exercise'})
    assert result['action']=='run_workflow'
    assert result['inputs']['content']=='model operated this'
