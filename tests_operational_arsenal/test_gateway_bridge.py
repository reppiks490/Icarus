"""Offline contract test for Icarus gateway v1 command work, using owned HTTP fixture."""
import hashlib
import json
import threading
from datetime import datetime,timezone,timedelta
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

import pytest

from icarus_operational_arsenal.__main__ import manifest,workflow
from icarus_operational_arsenal.contracts import Grant
from icarus_operational_arsenal.fixture_app import make_fixture_server
from icarus_operational_arsenal.adapters import HttpApplicationAdapter
from icarus_operational_arsenal.runner import WorkflowRunner
from icarus_operational_arsenal.journal import OperationJournal
from icarus_operational_arsenal.gateway_bridge import CommandGatewayClient, OperationalWorkBridge, GatewayBridgeError


@pytest.fixture
def command_gateway():
    works={}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def respond(self,status,body):
            raw=json.dumps(body).encode()
            self.send_response(status)
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(raw)))
            self.end_headers(); self.wfile.write(raw)
        def actor(self):
            token=self.headers.get('Authorization','')
            return {'Bearer owner-test':'owner','Bearer worker-test':'worker'}.get(token)
        def do_GET(self):
            who=self.actor()
            if not who:return self.respond(401,{'error':'auth'})
            if self.path=='/v1/identity':return self.respond(200,{'principal_id':who,'principal_kind':'agent' if who=='worker' else 'human','execution_authorized':False})
            if self.path.startswith('/v1/work/'):
                wid=self.path.rsplit('/',1)[-1]
                if wid not in works:return self.respond(404,{'code':'WORK_NOT_FOUND'})
                return self.respond(200,{'work':works[wid]})
            self.respond(404,{})
        def do_POST(self):
            who=self.actor()
            if not who:return self.respond(401,{'error':'auth'})
            length=int(self.headers.get('Content-Length','0'))
            body=json.loads(self.rfile.read(length))
            if self.path=='/v1/work':
                if who!='owner' or body['target_id']!='worker' or body['work_kind']!='delegation':
                    return self.respond(400,{'error':'contract'})
                wid=hashlib.sha256((who+body['idempotency_key']).encode()).hexdigest()
                if wid not in works:
                    works[wid]={'work_id':wid,'state':'OPEN','head_event_id':'root:'+wid[:12],
                                'target_id':'worker','assignee':None,'work_kind':'delegation'}
                return self.respond(201,{'work':works[wid],'result':{'applied':True},'execution_authorized':False})
            if self.path.startswith('/v1/work/') and self.path.endswith('/transitions'):
                wid=self.path.split('/')[3]
                if wid not in works:return self.respond(404,{'error':'unknown'})
                w=works[wid]; t=body['transition']; needed={
                    ('OPEN','accepted'):('ACCEPTED','worker'),
                    ('ACCEPTED','started'):('IN_PROGRESS','worker'),
                    ('IN_PROGRESS','completed'):('COMPLETED','worker')}
                expected=needed.get((w['state'],t))
                if (not expected or expected[1]!=who or body['expected_head_event_id']!=w['head_event_id']):
                    return self.respond(409,{'error':'invalid transition'})
                w['state']=expected[0];w['assignee']='worker';w['head_event_id']=t+':'+wid[:12]
                if t=='completed':w['final_result']=body['data']['result']
                return self.respond(200,{'work':w,'result':{'applied':True,'state':w['state']},'execution_authorized':False})
            self.respond(404,{})
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
    try:yield f'http://127.0.0.1:{server.server_port}',works
    finally:server.shutdown();server.server_close();th.join(timeout=3)


@pytest.fixture
def local_runner(tmp_path):
    server=make_fixture_server(tmp_path/'app.sqlite',api_key='fixture-key')
    th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
    base=f'http://127.0.0.1:{server.server_port}'
    grant=Grant('gateway-test',frozenset(manifest()['operations']),base,
                (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),10,True)
    runner=WorkflowRunner(OperationJournal(tmp_path/'operations.sqlite'),HttpApplicationAdapter(base,'fixture-key',manifest()),grant)
    try:yield runner
    finally:runner.journal.close();server.shutdown();server.server_close();th.join(timeout=3)


def test_authenticated_command_gateway_delivers_completed_operation(command_gateway,local_runner):
    url,works=command_gateway
    author=CommandGatewayClient(url,'owner-test')
    executor=CommandGatewayClient(url,'worker-test')
    result=OperationalWorkBridge(author,executor,local_runner).run('icarus-gateway-demo',workflow(),{'name':'Bridge','content':'from gateway'})
    assert result['gateway_work_state']=='COMPLETED'
    assert result['operation']['outputs']['output']['content']=='FROM GATEWAY'
    assert works[result['work_id']]['final_result']['operation_status']=='succeeded'
    assert len(local_runner.journal.list_steps(result['work_id']))==4
    again=OperationalWorkBridge(author,executor,local_runner).run('icarus-gateway-demo',workflow(),{'name':'Bridge','content':'from gateway'})
    assert again['gateway_work_state']=='COMPLETED'
    assert len(works)==1


def test_wrong_gateway_bearer_fails_without_creating_work(command_gateway,local_runner):
    url,works=command_gateway
    with pytest.raises(GatewayBridgeError):
        OperationalWorkBridge(CommandGatewayClient(url,'wrong'),CommandGatewayClient(url,'worker-test'),local_runner).run('blocked',workflow(),{'name':'No','content':'No'})
    assert not works


def test_no_remote_untrusted_gateway_binding():
    with pytest.raises(ValueError,match='loopback'):
        CommandGatewayClient('https://external.invalid','secret')
