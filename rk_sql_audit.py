"""Conservative AST check for SQL execution arguments. No source execution.
Not a taint analyzer: unresolved dynamic SQL is a review item, not a vulnerability.
Only exact reviewed AST sites in unchanged files may be recorded as reviewed.
"""
from __future__ import annotations
import ast
import hashlib
import json
from pathlib import Path

LEDGER = Path('docs/security/sql_reviews_dev32.json')
SINKS = frozenset(('execute', 'executemany', 'executescript'))


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def literal_sql(node):
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str)
    if isinstance(node, ast.JoinedStr):
        return all(isinstance(part, ast.Constant) and isinstance(part.value, str) for part in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return literal_sql(node.left) and literal_sql(node.right)
    if isinstance(node, ast.IfExp):
        return literal_sql(node.body) and literal_sql(node.orelse)
    return False


def dynamic_sites(tree):
    result=[]
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn=node.func
        if not isinstance(fn,(ast.Attribute,ast.Name)) or (fn.attr if isinstance(fn,ast.Attribute) else fn.id) not in SINKS:
            continue
        arg=node.args[0] if node.args else next((kw.value for kw in node.keywords if kw.arg in ('sql','query','sql_script','script','operation')),None)
        if arg is not None and literal_sql(arg):
            continue
        first=arg.lineno if arg is not None else node.lineno
        last=arg.end_lineno if arg is not None else node.end_lineno
        result.append({'line':node.lineno,'column':node.col_offset,'sql_start':first,'sql_end':last,
                       'fingerprint':digest(ast.dump(node,include_attributes=False))})
    return sorted(result,key=lambda x:(x['line'],x['column']))


def load_reviews(root):
    path=Path(root)/LEDGER
    if not path.exists():return {}
    doc=json.loads(path.read_text('utf-8'))
    if doc.get('format')!=1 or not isinstance(doc.get('files'),dict):
        raise ValueError('Nieprawidłowy rejestr przeglądu SQL.')
    return doc['files']


def inspect_sql(tree,source,relative,reviews):
    """Return unresolved and explicitly reviewed sites, preserving both lists."""
    current=digest(source)
    entry=reviews.get(str(relative).replace('\\','/'),{})
    approved={}
    if entry.get('source_sha256')==current:
        approved={(x['line'],x['column'],x['fingerprint']):x for x in entry.get('sites',[])}
    unresolved=[];reviewed=[]
    for site in dynamic_sites(tree):
        prior=approved.get((site['line'],site['column'],site['fingerprint']))
        if prior and prior.get('reason'):
            reviewed.append(dict(site,reason=prior['reason'],legacy_ids=prior.get('legacy_ids',[])))
        else:
            unresolved.append(site)
    return unresolved,reviewed
