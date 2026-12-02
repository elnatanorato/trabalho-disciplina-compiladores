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


def _genset_markers_label(node: ast.DeclGenset) -> str:
    markers = []
    if node.is_disjoint:
        markers.append("disjoint")
    if node.is_complete:
        markers.append("complete")
    return " ".join(markers) if markers else "sem marcadores"


def _identity_specializations(project: Project, specializations):
    def _could_supply_kind(reference):
        if reference.target is not None:
            return reference.target.node.stereotype != ast.Stereotype.ROLE_MIXIN
        candidates = project.table.reference_candidates(reference)
        return not candidates or any(
            candidate.category == "class"
            and candidate.node.stereotype != ast.Stereotype.ROLE_MIXIN
            for candidate in candidates
        )

    return {
        key: [ref for ref in references if _could_supply_kind(ref)]
        for key, references in specializations.items()
    }


def _kind_ancestry(symbol: Symbol, identity_parents):
    """Verifica se a classe é kind ou herda de um kind sem depender de roleMixin."""
    if symbol.category == "class" and symbol.node.stereotype == ast.Stereotype.KIND:
        return True, [symbol.name], False
    ancestors = class_ancestors(symbol, identity_parents)
    kinds = [
        ancestor.name for ancestor in ancestors
        if ancestor.category == "class" and ancestor.node.stereotype == ast.Stereotype.KIND
    ]
    if kinds:
        return True, list(dict.fromkeys(kinds)), False
    unresolved = any(
        reference.target is None
        for node in (symbol, *ancestors)
        for reference in identity_parents.get(node.key, ())
    )
    return False, [], unresolved


def check_cycles(project: Project):
    """Detecta ciclos de herança retornando diagnósticos estruturados."""
    from compilador.semantic_errors import SemanticCheck, SemanticIssue

    specializations = project.table.class_specializations()
    seen = {}
    cycles = []
    recorded = set()

    def collect(cycle):
        signature = tuple(symbol.key for symbol in cycle)
        if signature in recorded:
            return
        recorded.add(signature)
        cycles.append(cycle)

    for symbol in project.symbols.values():
        if symbol.category == "class" and symbol.key not in seen:
            search(specializations, symbol, {}, seen, collect)

    issues = []
    for cycle in cycles:
        crosses_packages = len({symbol.package for symbol in cycle}) > 1
        names = [
            f"{symbol.package}::{symbol.name}" if crosses_packages else symbol.name
            for symbol in cycle
        ]
        issues.append(SemanticIssue(
            "inheritance_cycle",
            cycle[0],
            details=f"Ciclo detectado: {' -> '.join(names)}.",
        ))
    return SemanticCheck(issues=tuple(issues), coverage=("Detecção de ciclos de herança",))


def check_subkind_role_phase(project: Project):
    """Reconhece os padrões subkind, role e phase retornando SemanticCheck."""
    from compilador.semantic_errors import PatternFinding, PatternKind, SemanticCheck, SemanticIssue

    target_stereotypes = {
        ast.Stereotype.SUBKIND,
        ast.Stereotype.ROLE,
        ast.Stereotype.PHASE,
    }
    specializations = project.table.class_specializations()
    identity_parents = _identity_specializations(project, specializations)
    gensets = genset_references(project)

    findings = []
    blocked_notes = []
    covered_in_genset = set()

    # 1. Avalia gensets de subkind, role e phase (roleMixin é tratado em check_role_mixins).
    for symbol in project.symbols.values():
        if symbol.category != "genset":
            continue
        node = cast(ast.DeclGenset, symbol.node)
        references = gensets.get(symbol.key, {})
        general_ref = references.get("general")
        specific_refs = [
            reference for field, reference in sorted(references.items())
            if field.startswith("specifics[")
        ]
        general = general_ref.target if general_ref is not None else None
        if (general is not None and general.category == "class"
                and general.node.stereotype == ast.Stereotype.ROLE_MIXIN):
            continue

        resolved_specifics = [
            ref.target for ref in specific_refs
            if ref.target is not None and ref.target.category == "class"
        ]
        unresolved_general = general is None
        unresolved_specifics = any(ref.target is None for ref in specific_refs)

        relevant = [
            spec.node.stereotype for spec in resolved_specifics
            if spec.node.stereotype in target_stereotypes
        ]
        if not relevant:
            if unresolved_specifics and general is not None and general.category == "class":
                has_kind, _, _ = _kind_ancestry(general, identity_parents)
                if has_kind:
                    blocked_notes.append(
                        f"{symbol.package}::{symbol.name}: referências específicas não resolvidas impedem identificar o padrão do genset."
                    )
            continue

        distinct_stereotypes = {spec.node.stereotype for spec in resolved_specifics}
        elements = [
            f"geral: {general.name if general is not None else node.general}",
            f"específicas: {', '.join(spec.name for spec in resolved_specifics) or ', '.join(node.specifics)}",
        ]
        markers = _genset_markers_label(node)

        if len(distinct_stereotypes) > 1:
            anchor_pattern = PatternKind(relevant[0].value)
            found_types = ", ".join(sorted(str(st) for st in distinct_stereotypes))
            findings.append(PatternFinding(
                anchor_pattern,
                symbol,
                missing=(SemanticIssue(
                    "genset_mixed_stereotypes",
                    symbol,
                    details=f"Estereótipos encontrados: {found_types}.",
                ),),
                variant=f"genset misto ({markers})",
                elements=tuple(elements),
            ))
            continue

        stereotype = relevant[0]
        pattern = PatternKind(stereotype.value)

        if unresolved_general or unresolved_specifics:
            findings.append(PatternFinding(
                pattern,
                symbol,
                variant=f"genset ({markers})",
                blocked="Há referências não resolvidas no genset.",
                elements=tuple(elements),
            ))
            continue

        distinct_specifics = list({spec.key: spec for spec in resolved_specifics}.values())
        issues = []

        has_kind, _, unresolved_kind = _kind_ancestry(general, identity_parents)
        if not has_kind:
            if unresolved_kind:
                findings.append(PatternFinding(
                    pattern,
                    symbol,
                    variant=f"genset ({markers})",
                    blocked="Há referências de herança não resolvidas na busca pelo kind do geral.",
                    elements=tuple(elements),
                ))
                continue
            issues.append(SemanticIssue(
                f"{stereotype.value}_missing_kind",
                symbol,
                details=f"A classe geral '{general.name}' não é kind nem herda de kind.",
            ))

        mismatched = [
            spec.name for spec in distinct_specifics
            if not any(ref.target is general for ref in specializations.get(spec.key, ()))
        ]
        if mismatched:
            issues.append(SemanticIssue(
                "genset_specific_mismatch",
                symbol,
                details=f"Não especializam '{general.name}': {', '.join(mismatched)}.",
            ))

        if stereotype == ast.Stereotype.PHASE and len(distinct_specifics) < 2:
            issues.append(SemanticIssue(
                "genset_insufficient_specifics",
                symbol,
                details="Genset de phase requer pelo menos duas phases distintas.",
            ))

        if stereotype in {ast.Stereotype.SUBKIND, ast.Stereotype.PHASE} and not node.is_disjoint:
            issues.append(SemanticIssue("genset_missing_disjoint", symbol))
        elif stereotype == ast.Stereotype.ROLE and node.is_disjoint:
            issues.append(SemanticIssue("role_genset_disjoint", symbol))

        for spec in distinct_specifics:
            if spec.name not in mismatched:
                covered_in_genset.add(spec.key)

        variant = f"genset ({markers})" if not issues else f"genset incompleto ({markers})"
        findings.append(PatternFinding(
            pattern,
            symbol,
            missing=tuple(issues),
            variant=variant,
            elements=tuple(elements),
        ))

    # 2. Avalia restrições por classe para subkind, role e phase.
    for symbol in project.symbols.values():
        if symbol.category != "class":
            continue
        node = cast(ast.DeclClass, symbol.node)
        stereotype = node.stereotype
        if stereotype not in target_stereotypes:
            continue

        pattern = PatternKind(stereotype.value)
        has_kind, kind_names, unresolved_kind = _kind_ancestry(symbol, identity_parents)

        if not has_kind and unresolved_kind:
            if symbol.key not in covered_in_genset:
                findings.append(PatternFinding(
                    pattern,
                    symbol,
                    variant="especialização",
                    blocked="Há referências de herança não resolvidas na busca pela classe-mãe kind.",
                ))
            continue

        missing = []
        elements = []
        if kind_names:
            elements.append(f"kind: {', '.join(kind_names)}")
        if not has_kind:
            missing.append(SemanticIssue(f"{stereotype.value}_missing_kind", symbol))

        siblings = []
        if stereotype == ast.Stereotype.PHASE:
            seen_siblings = set()
            for reference in specializations.get(symbol.key, ()):
                parent = reference.target
                if (parent is None or parent.category != "class"
                        or parent.node.stereotype == ast.Stereotype.ROLE_MIXIN):
                    continue
                for sibling in get_phases(project, parent, specializations):
                    if sibling.key != symbol.key and sibling.key not in seen_siblings:
                        seen_siblings.add(sibling.key)
                        siblings.append(sibling)
            if siblings:
                elements.append(f"irmãs: {', '.join(s.name for s in siblings)}")
            elif not unresolved_kind:
                missing.append(SemanticIssue("phase_missing_sibling", symbol))

        if missing:
            findings.append(PatternFinding(
                pattern,
                symbol,
                missing=tuple(missing),
                variant="especialização incompleta",
                elements=tuple(elements),
            ))
        elif symbol.key not in covered_in_genset:
            variant = (
                "especialização com irmã (sem genset)"
                if stereotype == ast.Stereotype.PHASE
                else "especialização direta (sem genset)"
            )
            findings.append(PatternFinding(
                pattern,
                symbol,
                variant=variant,
                elements=tuple(elements),
            ))

    return SemanticCheck(
        patterns=tuple(findings),
        coverage=("Padrões subkind, role e phase",),
        blocked=tuple(blocked_notes),
    )
