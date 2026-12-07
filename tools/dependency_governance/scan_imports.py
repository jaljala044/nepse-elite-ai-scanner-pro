"""Static AST inventory; never execute inspected scripts."""
import argparse
import ast
import json
import sys
from pathlib import Path

def scan(root):
    paths=sorted(root.rglob("*.py"))
    local={p.stem for p in paths}|{p.parent.name for p in paths if p.name=="__init__.py"}
    rows=[]
    for p in paths:
        try:
            tree=ast.parse(p.read_bytes(),filename=str(p))
        except (SyntaxError,UnicodeError) as e:
            rows.append({"path":p.relative_to(root).as_posix(),"error":str(e)})
            continue
        imports=set()
        for node in ast.walk(tree):
            if isinstance(node,ast.Import):
                imports.update((a.name.split(".")[0],False) for a in node.names)
            elif isinstance(node,ast.ImportFrom):
                imports.add(((node.module or "").split(".")[0],bool(node.level)))
        rows.append({"path":p.relative_to(root).as_posix(),"imports":[{"name":n,"classification":"local" if relative or n in local else "stdlib" if n in sys.stdlib_module_names else "external_or_unresolved"} for n,relative in sorted(imports)]})
    return {"files":rows,"python":sys.version.split()[0],"limitations":"Static imports only; local basename matching is heuristic; dynamic imports and executable calls not covered."}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    print(json.dumps(scan(p.parse_args().root),sort_keys=True,indent=2))
