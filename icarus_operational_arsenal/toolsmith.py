"""Compile a limited OpenAPI operation set into a versioned executable adapter.

The compiler intentionally supports only simple GET/POST relative paths.
It does not generate arbitrary code, execute remote specifications, or grant any
operation access. Caller-supplied Grant still controls every invocation.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile
from typing import Mapping, Any
from .contracts import CAP, strict_json

_PARAMETER = re.compile(r"\{([a-z][a-z0-9_]*)\}")
_PATH = re.compile(r"/[A-Za-z0-9_/{}/.-]+")
_VERSION = re.compile(r"\d+\.\d+\.\d+")
_MAX_OPERATIONS = 32


def _check_path(path: Any):
    if (not isinstance(path,str) or not _PATH.fullmatch(path) or path.startswith("//")
            or '..' in path or '\\' in path or '%' in path or '//' in path
            or '?' in path or '#' in path):
        raise ValueError('invalid adapter path')
    skeleton = _PARAMETER.sub('',path)
    if '{' in skeleton or '}' in skeleton:
        raise ValueError('invalid adapter path')
    return sorted(set(_PARAMETER.findall(path)))


def compile_openapi_adapter(document: Mapping[str, Any], adapter_id: str) -> dict:
    """Compile explicit, local-target API operations with no implicit authority."""
    if not isinstance(document,Mapping) or document.get('openapi') not in {'3.0.3','3.0.2','3.0.1','3.1.0'}:
        raise ValueError('unsupported OpenAPI document')
    if not isinstance(adapter_id,str) or not CAP.fullmatch(adapter_id):
        raise ValueError('invalid adapter identity')
    info = document.get('info')
    if not isinstance(info,dict) or not isinstance(info.get('version'),str) or not _VERSION.fullmatch(info['version']):
        raise ValueError('invalid semantic version')
    servers=document.get('servers',[])
    if servers:
        raise ValueError('OpenAPI server URLs cannot be embedded in a local adapter')
    paths=document.get('paths')
    if not isinstance(paths,dict) or not paths or len(paths)>_MAX_OPERATIONS:
        raise ValueError('invalid or oversized OpenAPI paths')
    ops={}
    for path,path_item in paths.items():
        required_params=_check_path(path)
        if not isinstance(path_item,dict) or not path_item:
            raise ValueError('invalid OpenAPI path item')
        for method,operation in path_item.items():
            if method not in {'get','post'}:
                raise ValueError('unsupported HTTP method')
            if not isinstance(operation,dict):
                raise ValueError('invalid OpenAPI operation')
            opid=operation.get('operationId')
            if not isinstance(opid,str) or not CAP.fullmatch(opid):
                raise ValueError('invalid operation identity')
            if opid in ops:raise ValueError('duplicate operationId')
            params=operation.get('parameters',[])
            if not isinstance(params,list):raise ValueError('invalid operation parameters')
            declared={}
            for p in params:
                if not isinstance(p,dict) or set(p)<{'name','in','required','schema'}:
                    raise ValueError('invalid parameter description')
                if p['in']!='path' or not isinstance(p['name'],str) or p['name'] in declared or p['required'] is not True:
                    raise ValueError('invalid or unsupported path parameter')
                schema=p['schema']
                if not isinstance(schema,dict) or schema.get('type')!='string':
                    raise ValueError('unsupported path parameter schema')
                declared[p['name']]=True
            if set(declared)!=set(required_params):raise ValueError('path parameter declaration mismatch')
            ops[opid]={'method':method.upper(),'path':path}
            if len(ops)>_MAX_OPERATIONS:raise ValueError('too many operations')
    manifest={'schema_version':'icarus-app-adapter-v1','adapter_id':adapter_id,
              'version':info['version'],'operations':dict(sorted(ops.items()))}
    strict_json(manifest)
    return manifest


def publish_candidate_manifest(manifest: Mapping[str,Any], path: str|Path) -> Path:
    """Atomically add an immutable candidate file; never overwrite a different tool."""
    from .adapters import HttpApplicationAdapter
    # Validate with the same runtime contract before putting a manifest on disk.
    HttpApplicationAdapter('http://127.0.0.1:12345','offline-validator',manifest)
    dest=Path(path)
    dest.parent.mkdir(parents=True,exist_ok=True)
    payload=(json.dumps(manifest,indent=2,sort_keys=True,ensure_ascii=False)+'\n').encode('utf-8')
    if dest.exists():
        if dest.read_bytes()==payload:return dest
        raise ValueError('candidate already exists with different content')
    with tempfile.NamedTemporaryFile(dir=dest.parent,prefix='icarus-toolsmith-',suffix='.json',delete=False) as tmp:
        tmp.write(payload)
        tmp.flush()
        os.fsync(tmp.fileno())
        candidate=Path(tmp.name)
    try:
        # Hard-link creation is atomic and exclusive even with concurrent workers.
        try:os.link(candidate,dest)
        except FileExistsError:
            if dest.read_bytes()!=payload:raise ValueError('candidate already exists with different content')
    finally:
        candidate.unlink(missing_ok=True)
    return dest
