"""Fails when a Stash plugin's Python modules break the code layout rules.

Run from a plugin repo's root: python <stashnet>/kit/python_modules.py [python-modules.json]. The JSON holds
  folder:  the plugin's Python folder,
  layers:  every module in it, lowest first. A module imports only modules before it, so there are no cycles,
  keep:    {module: {name: why}} of top-level functions and classes nothing in the plugin calls, on purpose
           (a library's API, a helper tests use).
It checks that
  - every module in the folder is in layers, and every module in layers exists,
  - a module imports only lower layers, and always as `import module` (aliases allowed), never
    `from module import NAME`, so moving a name breaks loudly here instead of at run time,
  - every `module.NAME` names something that module defines,
  - every top-level function and class is used somewhere in the plugin (dead code goes),
  - with pyflakes installed: no undefined names, unused variables or imports. An import another module
    uses as `module.NAME` counts as used.
Standard library only (pyflakes is optional), so any plugin's CI can run it.
"""
import ast
import json
import sys
from pathlib import Path


def top_level_names(tree):
    """What `module.NAME` can reach: everything a module defines or imports at its top level."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node in tree.body:
            names.add(node.name)
        elif isinstance(node, ast.Global):
            names.update(node.names)
    for node in tree.body:
        for sub in ast.walk(node) if isinstance(node, (ast.If, ast.Try, ast.With)) else [node]:
            if isinstance(sub, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                targets = sub.targets if isinstance(sub, ast.Assign) else [sub.target]
                for target in targets:
                    names.update(n.id for n in ast.walk(target) if isinstance(n, ast.Name))
            elif isinstance(sub, (ast.Import, ast.ImportFrom)):
                names.update((a.asname or a.name).split(".")[0] for a in sub.names)
            elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(sub.name)
    return names


def local_imports(tree, modules):
    """[(line, module, alias, is_from)] of the imports of the plugin's own modules."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [(node.lineno, a.name, a.asname or a.name, False) for a in node.names if a.name in modules]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module in modules:
            out.append((node.lineno, node.module, None, True))
    return out


def pyflakes_problems(files, used_elsewhere):
    try:
        from pyflakes import api, reporter, messages
    except ImportError:
        return [], False
    found = []

    class Collect(reporter.Reporter):
        def __init__(self):
            pass

        def flake(self, message):
            if isinstance(message, messages.UnusedImport) and message.message_args[0].split(".")[-1] in used_elsewhere:
                return
            found.append(f"{message.filename}:{message.lineno}: {message.message % message.message_args}")

        def syntaxError(self, filename, msg, lineno, offset, text):
            found.append(f"{filename}:{lineno}: {msg}")

        def unexpectedError(self, filename, msg):
            found.append(f"{filename}: {msg}")

    for path in files:
        api.checkPath(str(path), Collect())
    return found, True


def main():
    config_path = Path(sys.argv[1] if len(sys.argv) > 1 else "python-modules.json")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    folder, layers, keep = Path(config["folder"]), config["layers"], config.get("keep", {})
    files = {p.stem: p for p in sorted(folder.glob("*.py"))}
    trees = {name: ast.parse(path.read_text(encoding="utf-8"), str(path)) for name, path in files.items()}
    problems = [f"{folder}/{m}.py isn't in 'layers' in {config_path}: add it where it belongs" for m in files if m not in layers]
    problems += [f"'{m}' in 'layers' has no {folder}/{m}.py: take it out of {config_path}" for m in layers if m not in files]
    rank = {m: n for n, m in enumerate(layers)}
    defined = {m: top_level_names(t) for m, t in trees.items()}
    used = {m: set() for m in trees}  # names of each module that some module uses
    for m, tree in trees.items():
        where = f"{folder}/{m}.py"
        aliases = {}
        for line, target, alias, is_from in local_imports(tree, files):
            if is_from:
                problems.append(f"{where}:{line}: 'from {target} import ...': use 'import {target}' and {target}.NAME")
                continue
            if m in rank and target in rank and rank[target] >= rank[m]:
                problems.append(f"{where}:{line}: imports {target}, which isn't below it in 'layers'")
            aliases[alias] = target
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                used[m].add(node.id)
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in aliases:
                target = aliases[node.value.id]
                used[target].add(node.attr)
                if node.attr not in defined[target]:
                    problems.append(f"{where}:{node.lineno}: {node.value.id}.{node.attr}: {target} has no {node.attr}")
    for m, tree in trees.items():
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if node.name not in used[m] and node.name not in keep.get(m, []) and not node.name.startswith("__"):
                    problems.append(f"{folder}/{m}.py:{node.lineno}: {node.name} isn't used anywhere in the plugin: "
                                    f"remove it, or list it in 'keep' in {config_path} with why")
    used_elsewhere = set().union(*used.values()) if used else set()
    flakes, ran = pyflakes_problems(files.values(), used_elsewhere)
    problems += flakes
    if problems:
        sys.exit("\n".join(problems))
    print(f"{len(files)} modules keep to their layers and names{'' if ran else ' (pyflakes not installed, skipped)'}")


if __name__ == "__main__":
    main()
