"""CLI exposes agent reasoning demonstration and safe declarative tool generation."""
import json
from icarus_operational_arsenal.__main__ import main
from tests_operational_arsenal.test_toolsmith import doc


def test_cli_agent_demo_uses_real_owned_fixture(tmp_path,capsys):
    code=main(["agent-demo","--state-dir",str(tmp_path)])
    assert code==0
    output=json.loads(capsys.readouterr().out)
    assert output['state']=='succeeded'
    assert output['result']['outputs']['output']['content']=='AGENT BUILT'
    assert output['execution_authorized'] is False


def test_cli_compiles_api_schema_to_new_manifest_without_side_effects(tmp_path,capsys):
    spec=tmp_path/'openapi.json';spec.write_text(json.dumps(doc()),encoding='utf-8')
    target=tmp_path/'new-adapter.json'
    code=main(['compile-adapter','--spec',str(spec),'--adapter-id','owned-fixture','--output',str(target)])
    assert code==0
    result=json.loads(capsys.readouterr().out)
    assert result['candidate']==str(target)
    assert result['state']=='candidate'
    assert json.loads(target.read_text())['operations']['job.run']['path']=='/v2/jobs'
