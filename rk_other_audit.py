"""AST verification of legacy regex hits and narrowly reviewed non-SQL findings.
The legacy regex coverage is preserved; this is not a full exception-flow analysis.
"""
from __future__ import annotations
import ast
import hashlib
import json
from pathlib import Path
from rk_sql_audit import LEDGER


def executable_hit(tree,code,line):
    if code not in ('EVAL_OR_EXEC','BROAD_EXCEPT_PASS'):return True
    for node in ast.walk(tree):
        if code=='EVAL_OR_EXEC':
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in ('eval','exec') and node.func.lineno==line:
                return True
        elif isinstance(node,ast.ExceptHandler) and node.lineno==line:
            # Keep actual broad exception clauses, regardless of body form; the
            # original regex already determined whether this line is suspicious.
            if isinstance(node.type,ast.Name) and node.type.id in ('Exception','BaseException'):
                return True
    return False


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
