"""Static screen for pasted and generated code. Blocks obvious escapes before anything runs."""
import ast

BANNED_MODULES = {"os", "sys", "subprocess", "socket", "requests", "urllib", "http", "shutil", "pathlib",
                  "ctypes", "multiprocessing", "threading", "pickle", "importlib", "builtins", "httpx"}
BANNED_CALLS = {"eval", "exec", "open", "__import__", "compile", "input", "breakpoint"}
MAX_CHARS = 20000


def screen(code):
    """Returns None if OK, else a short reason string."""
    if not isinstance(code, str) or not code.strip():
        return "empty code"
    if len(code) > MAX_CHARS:
        return f"code longer than {MAX_CHARS} characters"
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"syntax error line {e.lineno}"
    has_f = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "f":
            has_f = True
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] in BANNED_MODULES:
                    return f"banned import: {a.name}"
        if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in BANNED_MODULES:
            return f"banned import: {node.module}"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BANNED_CALLS:
            return f"banned call: {node.func.id}()"
        if isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr.endswith("__") and node.attr not in ("__name__",):
            return f"banned attribute: {node.attr}"
    if not has_f:
        return "code must define a function f(x)"
    return None
