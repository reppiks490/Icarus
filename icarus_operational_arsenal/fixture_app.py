"""Owned loopback fixture service: persisted projects, uploads and job artifacts.

This is an offline integration target, not an ICARUS Plant listener or trading API.
"""
from __future__ import annotations

import json
import hashlib
import re
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
from uuid import uuid4

MAX_BODY = 64 * 1024
ID = re.compile(r"^[a-f0-9-]{36}$")


def make_fixture_server(db_path: str | Path, *, api_key: str) -> ThreadingHTTPServer:
    if not api_key or not isinstance(api_key,str):
        raise ValueError("a local fixture API key is required")
    db_path=str(db_path)
    with sqlite3.connect(db_path) as con:
        con.executescript("""
            CREATE TABLE IF NOT EXISTS projects(project_id TEXT PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS uploads(project_id TEXT PRIMARY KEY, content TEXT NOT NULL,
              FOREIGN KEY(project_id) REFERENCES projects(project_id));
            CREATE TABLE IF NOT EXISTS jobs(job_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, output TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS receipts(operation_id TEXT PRIMARY KEY, result_json TEXT NOT NULL, request_sha256 TEXT);
        """)
        if "request_sha256" not in {col[1] for col in con.execute("PRAGMA table_info(receipts)")}:
            con.execute("ALTER TABLE receipts ADD COLUMN request_sha256 TEXT")

    class Handler(BaseHTTPRequestHandler):
        protocol_version="HTTP/1.1"
        def log_message(self, *args):
            pass

        def send(self, status, body):
            raw=json.dumps(body,sort_keys=True,separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(raw)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.end_headers()
            self.wfile.write(raw)

        def authenticated(self):
            from hmac import compare_digest
            if not compare_digest(self.headers.get("X-ICARUS-FIXTURE-KEY", ""),api_key):
                self.send(401,{"error":"fixture authentication failed"})
                return False
            return True

        def do_GET(self):
            if not self.authenticated(): return
            path=urlsplit(self.path).path
            if path.startswith("/v1/receipts/"):
                operation_id=unquote(path.removeprefix("/v1/receipts/"))
                if len(operation_id)>128 or "/" in operation_id or not operation_id:
                    self.send(400,{"error":"invalid operation identity"});return
                with sqlite3.connect(db_path) as con:
                    row=con.execute("SELECT result_json FROM receipts WHERE operation_id=?",(operation_id,)).fetchone()
                self.send(200,json.loads(row[0])) if row else self.send(404,{"error":"unknown receipt"})
                return
            matched=re.fullmatch(r"/v2/jobs/([a-f0-9-]{36})/artifact",path)
            if matched:
                with sqlite3.connect(db_path) as con:
                    row=con.execute("SELECT output FROM jobs WHERE job_id=?",(matched.group(1),)).fetchone()
                self.send(200,{"content":row[0],"job_id":matched.group(1)}) if row else self.send(404,{"error":"unknown job"})
                return
            self.send(404,{"error":"route not found"})

        def do_POST(self):
            if not self.authenticated():return
            path=urlsplit(self.path).path
            raw_length=self.headers.get("Content-Length")
            try:
                length=int(raw_length)
                if length<0 or length>MAX_BODY:raise ValueError()
            except (TypeError,ValueError):
                self.send(413,{"error":"body length invalid"});return
            try:
                request_bytes=self.rfile.read(length)
                data=json.loads(request_bytes.decode("utf-8"))
                if not isinstance(data,dict):raise ValueError()
                op=self.headers.get("Idempotency-Key","")
                if not op or len(op)>128:raise ValueError()
            except (ValueError,UnicodeError):
                self.send(400,{"error":"invalid request"});return
            request_sha256=hashlib.sha256(path.encode("utf-8")+b"\0"+request_bytes).hexdigest()
            con=sqlite3.connect(db_path,timeout=10)
            try:
                con.execute("BEGIN IMMEDIATE")
                prior=con.execute("SELECT result_json,request_sha256 FROM receipts WHERE operation_id=?",(op,)).fetchone()
                if prior:
                    con.commit()
                    if prior[1] != request_sha256:
                        self.send(409,{"error":"conflicting operation identity"});return
                    self.send(200,json.loads(prior[0]));return
                if path=="/v1/projects":
                    name=data.get("name")
                    if not isinstance(name,str) or not 1<=len(name.strip())<=100:
                        raise ValueError("invalid name")
                    pid=str(uuid4())
                    con.execute("INSERT INTO projects VALUES(?,?)",(pid,name.strip()))
                    result={"project_id":pid,"name":name.strip()}
                elif re.fullmatch(r"/v1/projects/[a-f0-9-]{36}/artifact",path):
                    pid=path.split("/")[3]
                    content=data.get("content")
                    if not isinstance(content,str) or len(content)>16384:
                        raise ValueError("invalid content")
                    if not con.execute("SELECT 1 FROM projects WHERE project_id=?",(pid,)).fetchone():
                        self.send(404,{"error":"project not found"});con.rollback();return
                    con.execute("INSERT OR REPLACE INTO uploads VALUES(?,?)",(pid,content))
                    result={"project_id":pid,"uploaded":True,"size":len(content)}
                elif path=="/v2/jobs":
                    pid=data.get("project_id")
                    if not isinstance(pid,str):raise ValueError("invalid project_id")
                    upload=con.execute("SELECT content FROM uploads WHERE project_id=?",(pid,)).fetchone()
                    if not upload:
                        self.send(409,{"error":"no project upload"});con.rollback();return
                    jid=str(uuid4())
                    out=upload[0].upper()
                    con.execute("INSERT INTO jobs VALUES(?,?,?)",(jid,pid,out))
                    result={"job_id":jid,"project_id":pid,"state":"succeeded"}
                else:
                    con.rollback()
                    self.send(404,{"error":"route not found"});return
                con.execute("INSERT INTO receipts(operation_id,result_json,request_sha256) VALUES(?,?,?)",(op,json.dumps(result,sort_keys=True),request_sha256))
                con.commit()
                self.send(200,result)
            except ValueError as exc:
                con.rollback()
                self.send(400,{"error":str(exc)})
            except sqlite3.Error:
                con.rollback()
                self.send(500,{"error":"fixture storage failed"})
            finally:
                con.close()

    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    server.daemon_threads=True
    return server
