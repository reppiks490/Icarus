"""Versioned qualification of reusable deterministic operational workflows."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
from .contracts import STEP, normalize_workflow, strict_json


class SkillRegistry:
    def __init__(self,root:str|Path):
        self.root=Path(root)
        self.root.mkdir(parents=True,exist_ok=True)

    def _path(self,name:str):
        if not isinstance(name,str) or not STEP.fullmatch(name):
            raise ValueError("invalid skill name")
        return self.root/(name+".json")

    def qualify(self,name:str,workflow:dict,manifest:dict,receipts:list[dict])->dict:
        program=normalize_workflow(workflow)
        if not isinstance(receipts,list) or len(receipts)<2:
            raise ValueError("two qualifying missions are required")
        ids=[r.get("mission_id") for r in receipts if isinstance(r,dict) and r.get("state")=="succeeded"]
        if len(ids)!=len(receipts) or len(set(ids))!=len(ids):
            raise ValueError("two distinct successful mission receipts are required")
        adapter=manifest["adapter_id"]+"@"+manifest["version"]
        if any(r.get("adapter")!=adapter or r.get("workflow")!=program["name"] for r in receipts):
            raise ValueError("qualification receipts must match this adapter and workflow")
        digest=hashlib.sha256(strict_json({"workflow":program,"manifest":manifest}).encode()).hexdigest()
        result={"schema_version":"icarus-operational-skill-v1","state":"qualified", "name":name,
                "digest":digest,"workflow":program,"adapter":adapter,"manifest":manifest,"verification_missions":ids,
                "execution_authorized":False,"production_decision_authorized":False}
        path=self._path(name)
        if path.exists():
            old=json.loads(path.read_text())
            if old["digest"]!=digest:
                raise ValueError("existing qualified skill cannot be overwritten with a new version")
            return old
        path.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
        return result

    def get(self,name:str)->dict:
        return json.loads(self._path(name).read_text(encoding="utf-8"))
