"""Executed as a fresh subprocess per request — no state survives between runs.

Reads Python source from stdin, executes it, and prints:
  - regular stdout as captured program output
  - the value of a trailing expression (if any), prefixed with __RESULT__
  - any exception, prefixed with __ERROR__, to stderr
"""

import ast
import sys

_BLOCKED_MODULES = {
    "os", "sys", "subprocess", "socket", "shutil", "pathlib", "importlib",
    "ctypes", "multiprocessing", "threading", "asyncio", "io", "code",
    "inspect", "gc", "resource", "signal", "pty", "pdb",
}


def _guarded_import(name: str, *args: object, **kwargs: object) -> object:
    if name.split(".")[0] in _BLOCKED_MODULES:
        raise ImportError(f"module '{name}' is not available in the sandbox")
    return __import__(name, *args, **kwargs)


def main() -> None:
    code = sys.stdin.read()

    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        print(f"__ERROR__{exc}", file=sys.stderr)
        return

    safe_builtins = {
        name: getattr(__builtins__, name)
        for name in dir(__builtins__)
        if name not in {"open", "input", "exit", "quit", "__import__"}
    }
    safe_builtins["__import__"] = _guarded_import
    global_ns: dict = {"__builtins__": safe_builtins}

    try:
        result = None
        if tree.body and isinstance(tree.body[-1], ast.Expr):
            trailing = tree.body.pop()
            exec(compile(tree, "<sandbox>", "exec"), global_ns)
            result = eval(compile(ast.Expression(trailing.value), "<sandbox>", "eval"), global_ns)
        else:
            exec(compile(tree, "<sandbox>", "exec"), global_ns)
    except Exception as exc:  # noqa: BLE001 — deliberately catch-all, reported to caller
        print(f"__ERROR__{exc!r}", file=sys.stderr)
        return

    if result is not None:
        print(f"__RESULT__{result!r}")


if __name__ == "__main__":
    main()
