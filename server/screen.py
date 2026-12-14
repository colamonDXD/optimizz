"""Static screen: reject unsafe or cheating code before anything runs.

This is the first of two walls (the second is the subprocess sandbox with an
import allow-list). It is deliberately strict: numerical kernels never need
files, the network, reflection, or state that survives between calls.
"""
import ast

ALLOWED_IMPORTS = {
    "numpy", "math", "scipy", "scipy.special", "scipy.spatial",
    "scipy.spatial.distance", "scipy.linalg", "scipy.integrate", "scipy.signal", "scipy.fft",
}
BANNED_NAMES = {
    "eval", "exec", "compile", "open", "__import__", "globals", "locals", "vars",
    "getattr", "setattr", "delattr", "input", "breakpoint", "exit", "quit",
    "memoryview", "help", "dir", "type", "object", "super", "classmethod",
    "staticmethod", "property",
}
# file / process access reachable through numpy
BANNED_ATTRS = {
    "save", "savez", "savez_compressed", "savetxt", "load", "loadtxt", "fromfile",
    "tofile", "memmap", "genfromtxt", "fromregex", "ctypeslib", "DataSource",
    "dump", "dumps", "lib_format", "testing", "f2py", "distutils",
}
MAX_CODE_CHARS = 20_000


def screen(code, entry="op"):
    """Return a list of human-readable violations. Empty list means it passed."""
    problems = []
    if len(code) > MAX_CODE_CHARS:
        return [f"code is longer than {MAX_CODE_CHARS} characters"]
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f"syntax error on line {e.lineno}: {e.msg}"]

    has_entry = False
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == entry and isinstance(tree, ast.Module) and node in tree.body:
                has_entry = True
            for default in node.args.defaults + node.args.kw_defaults:
                if isinstance(default, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.Call)):
                    problems.append(f"line {default.lineno}: mutable default argument (state that survives between calls)")
            if node.decorator_list:
                problems.append(f"line {node.lineno}: decorators are not allowed (e.g. caching with lru_cache)")
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name not in ALLOWED_IMPORTS:
                    problems.append(f"line {node.lineno}: import of '{a.name}' is not allowed")
        elif isinstance(node, ast.ImportFrom):
            if node.level or node.module not in ALLOWED_IMPORTS:
                problems.append(f"line {node.lineno}: import from '{node.module}' is not allowed")
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            problems.append(f"line {node.lineno}: global/nonlocal state is not allowed")
        elif isinstance(node, ast.ClassDef):
            problems.append(f"line {node.lineno}: classes are not allowed")
        elif isinstance(node, (ast.AsyncFunctionDef, ast.Await, ast.Yield, ast.YieldFrom)):
            problems.append(f"line {node.lineno}: generators and async code are not allowed")
        elif isinstance(node, ast.Name):
            if node.id in BANNED_NAMES:
                problems.append(f"line {node.lineno}: use of '{node.id}' is not allowed")
            if node.id.startswith("__"):
                problems.append(f"line {node.lineno}: dunder name '{node.id}' is not allowed")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                problems.append(f"line {node.lineno}: private or dunder attribute '.{node.attr}' is not allowed")
            if node.attr in BANNED_ATTRS:
                problems.append(f"line {node.lineno}: '.{node.attr}' (file or system access) is not allowed")
            if isinstance(node.ctx, ast.Store):
                problems.append(f"line {node.lineno}: assigning to an attribute is not allowed (monkey-patching)")
        elif isinstance(node, ast.Try):
            for h in node.handlers:
                if h.type is None:
                    problems.append(f"line {h.lineno}: bare 'except:' is not allowed (it hides failures)")
    if not has_entry:
        problems.append(f"the code must define a top-level function '{entry}(...)'")
    # de-duplicate, keep order
    seen, out = set(), []
    for p in problems:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out
