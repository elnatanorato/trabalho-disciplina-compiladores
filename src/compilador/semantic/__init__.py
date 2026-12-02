"""Reconhecedor unificado dos seis padrões de projeto (ODPs) da linguagem TONTO."""

from __future__ import annotations

from typing import TYPE_CHECKING

from compilador.semantic.patterns import check_cycles, check_subkind_role_phase
from compilador.semantic.relational_patterns import (
    check_modes,
    check_relators,
    check_role_mixins,
)
from compilador.semantic_errors import SemanticCheck

if TYPE_CHECKING:
    from compilador.packages import Project


def recognize_patterns(project: Project) -> SemanticCheck:
    """Executa todos os reconhecedores de ODPs e detecção de ciclos sem efeitos colaterais."""
    checks = (
        check_subkind_role_phase(project),
        check_relators(project),
        check_modes(project),
        check_role_mixins(project),
        check_cycles(project),
    )
    return SemanticCheck(
        issues=tuple(issue for check in checks for issue in check.issues),
        patterns=tuple(finding for check in checks for finding in check.patterns),
        coverage=tuple(dict.fromkeys(item for check in checks for item in check.coverage)),
        blocked=tuple(dict.fromkeys(reason for check in checks for reason in check.blocked)),
    )


__all__ = [
    "check_cycles",
    "check_modes",
    "check_relators",
    "check_role_mixins",
    "check_subkind_role_phase",
    "recognize_patterns",
]
