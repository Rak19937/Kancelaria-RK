"""AST verification of legacy regex hits and narrowly reviewed non-SQL findings.
The legacy regex coverage is preserved; this is not a full exception-flow analysis.
"""
from __future__ import annotations
import ast
import hashlib
import json
from pathlib import Path
from rk_sql_audit import LEDGER


def ast_risk_hits(tree,code):
    """Actual AST sites, including multiline clauses and direct builtins aliases.
    Not a general dataflow analysis; dynamic aliasing remains a DEV4 review.
    """
    import ast
    if code=='EVAL_OR_EXEC':
        aliases={'eval','exec'}; modules={'builtins','__builtins__'}
        for n in ast.walk(tree):
            if isinstance(n,ast.ImportFrom) and n.module=='builtins':
                aliases.update(x.asname or x.name for x in n.names if x.name in ('eval','exec'))
            elif isinstance(n,ast.Import):
                modules.update(x.asname or x.name for x in n.names if x.name=='builtins')
        found=[]
        for n in ast.walk(tree):
            if not isinstance(n,ast.Call):continue
            f=n.func
            if (isinstance(f,ast.Name) and f.id in aliases) or (isinstance(f,ast.Attribute) and f.attr in ('eval','exec') and isinstance(f.value,ast.Name) and f.value.id in modules):
                found.append(f.lineno)
        return sorted(set(found))
    if code=='BROAD_EXCEPT_PASS':
        def broad(t):
            if isinstance(t,ast.Name):return t.id in ('Exception','BaseException')
            if isinstance(t,ast.Attribute):return isinstance(t.value,ast.Name) and t.value.id=='builtins' and t.attr in ('Exception','BaseException')
            if isinstance(t,ast.Tuple):return any(broad(x) for x in t.elts)
            return False
        def silent(n):
            body=n.body
            return len(body)==1 and (isinstance(body[0],ast.Pass) or (isinstance(body[0],ast.Return) and (body[0].value is None or isinstance(body[0].value,ast.Constant) and body[0].value.value is None)))
        return sorted({n.lineno for n in ast.walk(tree) if isinstance(n,ast.ExceptHandler) and broad(n.type) and silent(n)})
    return []


def executable_hit(tree,code,line):
    if code not in ('EVAL_OR_EXEC','BROAD_EXCEPT_PASS'):return True
    return line in ast_risk_hits(tree,code)


def source_hash(path):
    return hashlib.sha256(Path(path).read_bytes().replace(b'\r\n',b'\n')).hexdigest()


def apply_other_reviews(root,findings,active_sql_reviews):
    # load_reviews() already checked the complete source dependency inventory.
    # If it is stale, all explicit approvals are reopened, including exec/CI.
    if not active_sql_reviews:return findings,[]
    root=Path(root);ledger=json.loads((root/LEDGER).read_text('utf-8'))
    approvals=ledger.get('dev33_other_reviews',[])
    pending=[];accepted=[]
    for finding in findings:
        match=None
        for review in approvals:
            if review.get('code') not in ('EVAL_OR_EXEC','DUPLICATE_WORKFLOW_NAME'):continue
            if not all(review.get(k)==finding.get(k) for k in ('code','file','line','detail')):continue
            if not review.get('reason') or review.get('source_sha256')!=source_hash(root/finding['file']):continue
            if finding['code']=='DUPLICATE_WORKFLOW_NAME':
                active=root/'.github/workflows/main.yml'
                if not active.is_file() or source_hash(active)!=review['source_sha256']:continue
            match=review;break
        if match is None:pending.append(finding)
        else:accepted.append(dict(finding,reason=match['reason']))
    return pending,accepted
