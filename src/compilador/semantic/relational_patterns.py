from __future__ import annotations

from itertools import combinations
from typing import TYPE_CHECKING

from compilador import ast
from compilador.symbols import Reference

if TYPE_CHECKING:
    from compilador.packages import Project
    from compilador.semantic_errors import SemanticCheck


def _relation_endpoints(project):
    references = {(ref.source.key, ref.field): ref for ref in project.references}
    mediations, materials = [], []
    for relation in project.table.relations():
        if relation.node.at not in {ast.AtRelation.MEDIATION, ast.AtRelation.MATERIAL}:
            continue
        target = references[relation.key, "target"]
        if relation.owner is None:
            source = references[relation.key, "source"]
        else:
            source = project.symbols[relation.package, None, "class", relation.owner]
        group = mediations if relation.node.at == ast.AtRelation.MEDIATION else materials
        group.append((source, target))
    return mediations, materials


def _resolved(endpoint):
    return endpoint.target if isinstance(endpoint, Reference) else endpoint


def _could_match(project, endpoint, symbol):
    resolved = _resolved(endpoint)
    if resolved is not None:
        return resolved.key == symbol.key
    return (
        endpoint.name == symbol.name
        and symbol.category in endpoint.expected_categories
        and any(candidate.key == symbol.key for candidate in project.table.reference_candidates(endpoint))
    )


def _mediated_participants(project, relator, mediations):
    participants = []
    unresolved = False
    for source, target in mediations:
        if not _could_match(project, source, relator):
            if not _could_match(project, target, relator):
                continue
            source, target = target, source
        participant = _resolved(target)
        if _resolved(source) is None or participant is None:
            unresolved = True
        else:
            participants.append(participant)
    return participants, unresolved


def _matching_material(project, materials, participants):
    unresolved = False
    for source, target in materials:
        # Cada posição da lista corresponde a uma mediação distinta.
        for first, second in combinations(participants, 2):
            if (
                (_could_match(project, source, first) and _could_match(project, target, second))
                or (_could_match(project, source, second) and _could_match(project, target, first))
            ):
                if _resolved(source) is not None and _resolved(target) is not None:
                    return True, False
                unresolved = True
                break
    return False, unresolved


def check_relators(project: Project) -> SemanticCheck:
    """Reconhece os relators de um projeto cujas referências já foram resolvidas."""
    from compilador.semantic_errors import PatternFinding, PatternKind, SemanticCheck, SemanticIssue

    mediations, materials = _relation_endpoints(project)
    findings = []
    for symbol in project.symbols.values():
        if symbol.category != "class" or symbol.node.stereotype != ast.Stereotype.RELATOR:
            continue

        participants, unresolved_mediation = _mediated_participants(project, symbol, mediations)
        variant = "mediações"
        missing = ()
        blocked = ""
        elements = []
        if participants:
            elements.append(f"mediações ({len(participants)}): {', '.join(p.name for p in participants)}")
        if len(participants) < 2:
            if unresolved_mediation:
                blocked = "Há referências não resolvidas em mediações do relator."
            else:
                missing = (SemanticIssue("relator_missing_mediations", symbol),)
        else:
            material_found, unresolved_material = _matching_material(project, materials, participants)
            if material_found:
                variant = "mediações e material"
                elements.append("@material confirmada")
            elif unresolved_mediation or unresolved_material:
                blocked = "Referências não resolvidas impedem confirmar a relação material."
            else:
                missing = (SemanticIssue("relator_missing_material", symbol),)
        findings.append(PatternFinding(
            PatternKind.RELATOR, symbol, missing=missing, variant=variant,
            blocked=blocked, elements=tuple(elements),
        ))
    return SemanticCheck(patterns=tuple(findings), coverage=("Padrão relator",))


def check_modes(project: Project) -> SemanticCheck:
    """Verifica as relações que partem de cada mode num projeto já resolvido."""
    from compilador.semantic_errors import PatternFinding, PatternKind, SemanticCheck, SemanticIssue

    required = {
        ast.AtRelation.CHARACTERIZATION: "mode_missing_characterization",
        ast.AtRelation.EXTERNAL_DEPENDENCE: "mode_missing_external_dependence",
    }
    references = {(ref.source.key, ref.field): ref for ref in project.references}
    relations = []
    for relation in project.table.relations():
        stereotype = relation.node.at
        if stereotype not in required:
            continue
        if relation.owner is None:
            source = references[relation.key, "source"]
        else:
            source = project.symbols[relation.package, None, "class", relation.owner]
        relations.append((stereotype, source, references[relation.key, "target"]))

    findings = []
    for symbol in project.symbols.values():
        if symbol.category != "class" or symbol.node.stereotype != ast.Stereotype.MODE:
            continue
        confirmed, pending = set(), set()
        targets_by_type: dict[ast.AtRelation, list[str]] = {}
        for stereotype, source, target in relations:
            if not _could_match(project, source, symbol):
                continue
            if _resolved(source) is not None and target.target is not None:
                confirmed.add(stereotype)
                targets_by_type.setdefault(stereotype, []).append(target.target.name)
            else:
                pending.add(stereotype)

        missing = tuple(
            SemanticIssue(code, symbol)
            for stereotype, code in required.items()
            if stereotype not in confirmed and stereotype not in pending
        )
        unresolved = ", ".join(stereotype for stereotype in required
                               if stereotype in pending and stereotype not in confirmed)
        blocked = f"Há referências não resolvidas em: {unresolved}." if unresolved else ""
        if len(confirmed) == 2:
            variant = "characterization e externalDependence"
        elif ast.AtRelation.CHARACTERIZATION in confirmed:
            variant = "apenas characterization"
        elif ast.AtRelation.EXTERNAL_DEPENDENCE in confirmed:
            variant = "apenas externalDependence"
        else:
            variant = "sem relações"
        elements = tuple(
            f"{stereotype}: {', '.join(dict.fromkeys(targets_by_type[stereotype]))}"
            for stereotype in required
            if stereotype in targets_by_type
        )
        findings.append(PatternFinding(
            PatternKind.MODE, symbol, missing=missing, variant=variant,
            blocked=blocked, elements=elements,
        ))
    return SemanticCheck(patterns=tuple(findings), coverage=("Padrão mode",))


def _could_supply_kind(project, reference):
    if reference.target is not None:
        return reference.target.node.stereotype != ast.Stereotype.ROLE_MIXIN
    candidates = project.table.reference_candidates(reference)
    # Uma mãe ausente ainda pode fornecer um kind, mas um mixin não fornece identidade.
    return not candidates or any(
        candidate.category == "class" and candidate.node.stereotype != ast.Stereotype.ROLE_MIXIN
        for candidate in candidates
    )


def _roles_from_mixin_gensets(project, mixin, gensets, explicit_mixins, specializations):
    from compilador.semantic.patterns import class_ancestors

    mixin_ancestors = {ancestor.key for ancestor in class_ancestors(mixin, specializations)}
    confirmed, pending = set(), set()
    unresolved_specifics = False
    for references in gensets.values():
        general = references["general"]
        if not _could_match(project, general, mixin):
            continue
        specifics = [reference for field, reference in references.items()
                     if field.startswith("specifics[")]
        resolved = [reference.target for reference in specifics if reference.target is not None]
        if any(role.key not in explicit_mixins or role.key in mixin_ancestors
               for role in resolved):
            continue
        if any(explicit_mixins[role.key] and mixin.key not in explicit_mixins[role.key]
               for role in resolved):
            # Uma associação explícita exclusiva a outro mixin prevalece sobre o genset.
            continue
        if general.target is None or len(resolved) < len(specifics):
            pending.update(role.key for role in resolved)
            unresolved_specifics |= len(resolved) < len(specifics)
        else:
            confirmed.update(role.key for role in resolved)
    return confirmed, pending, unresolved_specifics


def _has_distinct_role_kinds(role_keys, kinds_by_role):
    kinds = [kinds_by_role[key] for key in role_keys if kinds_by_role[key]]
    return len(kinds) >= 2 and len(set().union(*kinds)) >= 2


def check_role_mixins(project: Project) -> SemanticCheck:
    """Reconhece RoleMixin por especialização explícita ou por genset resolvido."""
    from compilador.semantic.patterns import class_ancestors, genset_references
    from compilador.semantic_errors import PatternFinding, PatternKind, SemanticCheck, SemanticIssue

    specializations = project.table.class_specializations()
    gensets = genset_references(project)
    classes = [symbol for symbol in project.symbols.values() if symbol.category == "class"]
    mixins = [symbol for symbol in classes if symbol.node.stereotype == ast.Stereotype.ROLE_MIXIN]
    coverage = ("Padrão roleMixin",)
    if not mixins:
        return SemanticCheck(coverage=coverage)

    roles = [symbol for symbol in classes if symbol.node.stereotype == ast.Stereotype.ROLE]
    explicit_mixins = {}
    kinds_by_role = {}
    pending_kinds = set()
    # A associação a um mixin não fornece, por si só, um kind de origem ao role.
    identity_parents = {
        key: [reference for reference in references
              if _could_supply_kind(project, reference)]
        for key, references in specializations.items()
    }
    for role in roles:
        explicit_mixins[role.key] = {
            reference.target.key for reference in specializations.get(role.key, ())
            if (reference.target is not None
                and reference.target.node.stereotype == ast.Stereotype.ROLE_MIXIN)
        }
        ancestors = class_ancestors(role, identity_parents)
        kinds_by_role[role.key] = {ancestor.key for ancestor in ancestors
                                  if ancestor.node.stereotype == ast.Stereotype.KIND}
        if any(reference.target is None for ancestor in (role, *ancestors)
               for reference in identity_parents.get(ancestor.key, ())):
            pending_kinds.add(role.key)

    findings = []
    for mixin in mixins:
        explicit = {role.key for role in roles if mixin.key in explicit_mixins[role.key]}
        grouped, pending, unknown_specific = _roles_from_mixin_gensets(
            project, mixin, gensets, explicit_mixins, specializations,
        )
        associated = explicit | grouped
        complete = _has_distinct_role_kinds(associated, kinds_by_role)
        if _has_distinct_role_kinds(explicit, kinds_by_role):
            variant = "especialização explícita"
        elif _has_distinct_role_kinds(grouped, kinds_by_role):
            variant = "genset"
        elif explicit and (grouped - explicit):
            variant = "especialização explícita e genset"
        else:
            variant = "genset" if grouped or pending or unknown_specific else "especialização explícita"

        missing = ()
        blocked = ""
        if not complete:
            pending.update(
                role.key for role in roles if role.key not in associated and any(
                    reference.target is None and _could_match(project, reference, mixin)
                    for reference in specializations.get(role.key, ())
                )
            )
            if unknown_specific or pending - associated:
                blocked = "Há referências não resolvidas na associação de roles ao roleMixin."
            elif len(associated) < 2:
                missing = (SemanticIssue("rolemixin_missing_roles", mixin),)
            elif associated & pending_kinds:
                blocked = "Há referências de herança não resolvidas na busca pelos kinds."
            else:
                missing = (SemanticIssue("rolemixin_same_kind", mixin),)
        associated_roles = [role for role in roles if role.key in associated]
        distinct_kinds = []
        seen_kinds = set()
        for role in associated_roles:
            for kind_key in kinds_by_role[role.key]:
                if kind_key not in seen_kinds:
                    seen_kinds.add(kind_key)
                    distinct_kinds.append(project.symbols[kind_key].name)
        elements = []
        if associated_roles:
            elements.append(f"roles: {', '.join(role.name for role in associated_roles)}")
        if distinct_kinds:
            elements.append(f"kinds: {', '.join(distinct_kinds)}")
        findings.append(PatternFinding(
            PatternKind.ROLE_MIXIN, mixin, missing=missing, variant=variant,
            blocked=blocked, elements=tuple(elements),
        ))
    return SemanticCheck(patterns=tuple(findings), coverage=coverage)
