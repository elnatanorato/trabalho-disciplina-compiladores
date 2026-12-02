from typing import cast

from compilador import ast
from compilador.packages import Project
from compilador.symbols import Symbol


def subkind_role_phase_pattern(project: Project):
    specializations = project.table.class_specializations()
    gensets = genset_references(project)
    for symbol in project.symbols.values():
        if symbol.category == "genset":
            node = cast(ast.DeclGenset, symbol.node)

            references = gensets[symbol.key]
            general = references["general"].target

            if general is None:
                continue

            general_node = cast(ast.DeclClass, general.node)

            if general_node.stereotype != ast.Stereotype.KIND:
                continue

            specifics = [reference.target for field, reference in references.items()
                         if field.startswith("specifics[") and reference.target is not None]
            specifics_node = [cast(ast.DeclClass, specific.node) for specific in specifics]

            if not specifics_node:
                print(f"{symbol.name} deve ter pelo menos um specifics")
                continue

            for specific in specifics:
                if not any(reference.target is general
                           for reference in specializations.get(specific.key, ())):
                    print(f"{specific.name} deve especializar o {general_node.name}")

            stereotype = specifics_sterotype(symbol.name, specifics_node)

            if (
                stereotype == ast.Stereotype.SUBKIND
                or stereotype == ast.Stereotype.PHASE
            ) and not node.is_disjoint:
                print(f"{node.name} o disjoint é obrigatorio nesse caso")

            if stereotype == ast.Stereotype.ROLE and node.is_disjoint:
                print(f"{node.name} o disjoint não é permitido nesse caso")

            if stereotype == ast.Stereotype.PHASE and len(specifics_node) <= 1:
                print(f"{node.name} quando é phase é necessario ter pelo menos 2")

        elif symbol.category == "class":
            node = cast(ast.DeclClass, symbol.node)
            stereotype = node.stereotype

            if (
                stereotype != ast.Stereotype.SUBKIND
                and stereotype != ast.Stereotype.ROLE
                and stereotype != ast.Stereotype.PHASE
            ):
                continue

            if not node.specializes:
                print(f"{node.name} deve especializar um kind")
                continue

            parents = [reference.target for reference in specializations.get(symbol.key, ())
                       if reference.target is not None]
            if not parents:
                continue

            if any(parent is symbol for parent in parents):
                print(f"{node.name} não pode ser auto especializar")

            allowed_parents = [
                parent for parent in parents
                if parent.node.stereotype in {ast.Stereotype.KIND, ast.Stereotype.SUBKIND}
            ]
            if not allowed_parents:
                print(f"{node.name} deve especializar um kind ou subkind")
                continue

            if (
                stereotype == ast.Stereotype.PHASE
                and not any(len(get_phases(project, parent, specializations)) > 1
                            for parent in allowed_parents)
            ):
                print(f"{node.name} deve ter pelo menos uma irmã")


def genset_references(project: Project):
    references = {}
    for reference in project.references:
        if reference.source.category == "genset":
            references.setdefault(reference.source.key, {})[reference.field] = reference
    return references


def get_phases(project: Project, parent: Symbol, specializations):
    phases = []
    for symbol in project.symbols.values():
        if symbol.category == "class":
            node = cast(ast.DeclClass, symbol.node)
            if (
                node.stereotype == ast.Stereotype.PHASE
                and any(reference.target is parent
                        for reference in specializations.get(symbol.key, ()))
            ):
                phases.append(symbol)
    return phases


def specifics_sterotype(genset_name: str, specifics: list[ast.DeclClass]):
    stereotype = specifics[0].stereotype
    for node in specifics:
        if node.stereotype != stereotype:
            print(f"{genset_name} no specifcs todos devem ser do mesmo tipo")
            return None
    return stereotype


def detect_cycle(project: Project):
    specializations = project.table.class_specializations()
    seen = {}
    for symbol in project.symbols.values():
        if symbol.category == "class" and symbol.key not in seen:
            search(specializations, symbol, {}, seen, report_cycle)


def class_ancestors(symbol: Symbol, specializations):
    """Retorna os ancestrais resolvidos uma vez cada, mesmo em grafos com ciclos."""
    seen = {}
    search(specializations, symbol, {}, seen)
    del seen[symbol.key]
    return tuple(seen.values())


def search(specializations, symbol: Symbol, path, seen, on_cycle=None):
    seen[symbol.key] = symbol
    path[symbol.key] = symbol
    for reference in specializations.get(symbol.key, ()):
        parent = reference.target
        if parent is None:
            continue
        if parent.key in path:
            if on_cycle is not None:
                keys = list(path)
                cycle = [path[key] for key in keys[keys.index(parent.key):]]
                on_cycle([*cycle, parent])
        elif parent.key not in seen:
            search(specializations, parent, path, seen, on_cycle)
    del path[symbol.key]


def report_cycle(cycle):
    crosses_packages = len({symbol.package for symbol in cycle}) > 1
    names = [f"{symbol.package}::{symbol.name}" if crosses_packages else symbol.name
             for symbol in cycle]
    print(f"ciclo detectado: {' -> '.join(names)}")
