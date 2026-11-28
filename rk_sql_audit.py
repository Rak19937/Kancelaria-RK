"""Conservative AST check for SQL execution arguments. No source execution.
Not a taint analyzer: unresolved dynamic SQL is a review item, not a vulnerability.
Exact sites require an unchanged source/dependency inventory.
A changed dependency reopens approvals; never auto-renew them.
"""
from __future__ import annotations
import ast
import hashlib
import json
import os
import sys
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


# Conservative dependency policy: cover Python, SQL, build/launcher and workflow
# sources, including additions. Ignore generated caches/build outputs as the audit does.
DEPENDENCY_EXCLUDED=frozenset(('.git','.venv','venv','build','dist','__pycache__','.pytest_cache','.mypy_cache'))
DEPENDENCY_SUFFIXES=frozenset(('.py','.pyw','.sql','.spec','.sh','.bat','.cmd','.ps1','.vbs','.yml','.yaml','.toml','.js','.cjs','.mjs'))


def dependency_inventory(root):
    root=Path(root)
    result={}
    def fail(error):
        raise error
    for folder,dirs,files in os.walk(root,topdown=True,followlinks=False,onerror=fail):
        here=Path(folder)
        dirs[:]=sorted(d for d in dirs if d not in DEPENDENCY_EXCLUDED)
        for d in dirs:
            if (here/d).is_symlink():
                raise ValueError('Symlink directory in SQL dependency inventory: '+str(here/d))
        for name in sorted(files):
            p=here/name
            if p.suffix.lower() not in DEPENDENCY_SUFFIXES and not (name.lower().startswith('requirements') and p.suffix.lower()=='.txt'):
                continue
            if p.is_symlink() or not p.is_file():
                raise ValueError('Invalid SQL dependency: '+str(p))
            # Git checkout line endings differ between Windows and Linux.
            result[p.relative_to(root).as_posix()]=hashlib.sha256(p.read_bytes().replace(b'\r\n',b'\n')).hexdigest()
    return dict(sorted(result.items()))


def load_reviews(root):
    path=Path(root)/LEDGER
    if not path.exists():return {}
    doc=json.loads(path.read_text('utf-8'))
    if doc.get('format')==1:
        print('SQL REVIEW STALE: legacy ledger has no dependency inventory',file=sys.stderr)
        return {}
    if doc.get('format')!=2 or not isinstance(doc.get('files'),dict) or not isinstance(doc.get('dependency_inventory'),dict):
        raise ValueError('Nieprawidłowy rejestr przeglądu SQL.')
    try:
        current=dependency_inventory(root)
    except (OSError,ValueError) as exc:
        print('SQL REVIEW STALE: dependency inventory unavailable: '+str(exc),file=sys.stderr)
        return {}
    expected=doc['dependency_inventory']
    if current!=expected:
        changed=sorted(k for k in set(current)|set(expected) if current.get(k)!=expected.get(k))
        print(f'SQL REVIEW STALE: {len(changed)} changed dependencies; approvals reopened: '+', '.join(changed[:12]),file=sys.stderr)
        return {}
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
