"""Diagnósticos e coerção semântica, independentes do reconhecedor de ODPs.

As verificações locais são parciais: validam somente marcadores de gensets.
Um reconhecedor externo pode fornecer padrões completos/incompletos pelo
contrato SemanticCheck, sem precisar imprimir ou alterar o projeto.
"""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from compilador import ast
from compilador.symbols import Symbol

if TYPE_CHECKING:
    from compilador.packages import Project


class PatternKind(StrEnum):
    SUBKIND = "subkind"
    ROLE = "role"
    PHASE = "phase"
    RELATOR = "relator"
    MODE = "mode"
    ROLE_MIXIN = "roleMixin"


ISSUE_CATALOG = {
    "subkind_missing_kind": (
        "Subkind sem classe-mãe kind confirmada.",
        "Declare ou ajuste a especialização para uma classe kind, conforme o padrão adotado.",
    ),
    "role_missing_kind": (
        "Role sem classe-mãe kind confirmada.",
        "Declare ou ajuste a especialização para uma classe kind; não crie uma mãe arbitrária.",
    ),
    "phase_missing_kind": (
        "Phase sem classe-mãe kind confirmada.",
        "Associe a phase à classe kind que fornece sua identidade.",
    ),
    "phase_missing_sibling": (
        "Phase sem outra phase irmã confirmada.",
        "Modele pelo menos outra phase que especialize a mesma classe kind.",
    ),
    "relator_missing_mediations": (
        "Relator sem as duas mediações exigidas pelo padrão.",
        "Declare mediações com os participantes apropriados; os destinos não podem ser inventados pelo analisador.",
    ),
    "relator_missing_material": (
        "Relator sem relação material correspondente confirmada.",
        "Declare a relação @material entre os participantes mediados pelo relator.",
    ),
    "mode_missing_characterization": (
        "Mode sem relação characterization confirmada.",
        "Declare @characterization ligando o mode ao portador apropriado.",
    ),
    "mode_missing_external_dependence": (
        "Mode sem relação externalDependence confirmada.",
        "Declare @externalDependence com o destino apropriado ao modelo.",
    ),
    "rolemixin_missing_roles": (
        "RoleMixin sem os roles exigidos pelo padrão confirmados.",
        "Modele os roles que especializam o roleMixin e os respectivos kinds.",
    ),
    "rolemixin_same_kind": (
        "RoleMixin sem roles de kinds distintos confirmados.",
        "Revise os kinds de origem dos roles; não troque estereótipos apenas para eliminar o erro.",
    ),
    "genset_missing_disjoint": (
        "Genset de phases ou subkinds sem o marcador disjoint exigido no PDF.",
        "Adicione disjoint ao genset; a coerção opcional pode aplicar esse ajuste em memória.",
    ),
    "rolemixin_genset_missing_disjoint": (
        "Genset de roleMixin sem o marcador disjoint exigido no modelo canônico do PDF.",
        "Adicione disjoint ao genset de roleMixin; a coerção opcional pode aplicar esse ajuste em memória.",
    ),
    "role_genset_disjoint": (
        "Genset de roles com disjoint, divergindo do modelo canônico do PDF.",
        "Segundo o critério desta tarefa, remova disjoint; a coerção opcional pode aplicar esse ajuste em memória.",
    ),
    "genset_mixed_stereotypes": (
        "Genset com classes específicas de estereótipos diferentes.",
        "Agrupe no mesmo genset apenas classes específicas com o mesmo estereótipo.",
    ),
    "genset_specific_mismatch": (
        "Classe específica do genset não especializa a classe general informada.",
        "Adicione a especialização correspondente na classe específica ou ajuste o genset.",
    ),
    "genset_insufficient_specifics": (
        "Genset com número insuficiente de classes específicas para o padrão.",
        "Declare pelo menos duas classes específicas compatíveis no genset.",
    ),
    "inheritance_cycle": (
        "Ciclo de herança detectado na hierarquia de especializações.",
        "Remova a especialização circular para preservar a hierarquia de identidade.",
    ),
}

COERCIBLE_DISJOINT_CODES = {
    "genset_missing_disjoint": True,
    "rolemixin_genset_missing_disjoint": True,
    "role_genset_disjoint": False,
}


def issue_label(code: str) -> str:
    """Retorna uma descrição legível para exibição em tabelas semânticas."""
    message, _ = ISSUE_CATALOG[code]
    return f"{message.rstrip('.')} ({code})"


@dataclass(frozen=True)
class SemanticIssue:
    code: str
    subject: Symbol
    details: str = ""

    def __post_init__(self):
        if self.code not in ISSUE_CATALOG:
            raise ValueError(f"Código semântico desconhecido: {self.code}")

    def diagnostic(self):
        message, suggestion = ISSUE_CATALOG[self.code]
        message = f"'{self.subject.package}::{self.subject.name}': {message}"
        if self.details:
            message += f" {self.details}"
        return {
            "stage": "semantic", "code": self.code, "file": self.subject.file,
            "line": self.subject.line, "column": self.subject.column,
            "message": message, "suggestion": suggestion,
        }


@dataclass(frozen=True)
class PatternFinding:
    """Resultado estruturado de um candidato/padrão semântico.

    missing vazio significa completo segundo o reconhecedor, NÃO segundo este
    módulo. blocked distingue contexto inconclusivo de dependência ausente.
    variant identifica a alternativa/sobrecarga avaliada pelo reconhecedor.
    elements descreve opcionalmente os participantes relevantes do padrão.
    """

    pattern: PatternKind
    subject: Symbol
    missing: tuple[SemanticIssue, ...] = ()
    variant: str = "canônico"
    blocked: str = ""
    elements: tuple[str, ...] = ()

    @property
    def status(self):
        if self.blocked:
            return "bloqueado"
        return "incompleto" if self.missing else "completo"


@dataclass(frozen=True)
class SemanticCheck:
    issues: tuple[SemanticIssue, ...] = ()
    patterns: tuple[PatternFinding, ...] = ()
    coverage: tuple[str, ...] = ()
    blocked: tuple[str, ...] = ()

    @property
    def diagnostics(self):
        # Um problema pode aparecer tanto na lista geral quanto numa sobrecarga.
        issues = [*self.issues, *(issue for finding in self.patterns if not finding.blocked
                                  for issue in finding.missing)]
        seen = set()
        result = []
        for issue in issues:
            key = (issue.code, issue.subject.key, issue.details)
            if key not in seen:
                seen.add(key)
                result.append(issue.diagnostic())
        return result


@dataclass(frozen=True)
class AppliedCoercion:
    symbol_key: tuple
    diagnostic: dict
    before: object
    after: object
    field: str = "is_disjoint"


@dataclass(frozen=True)
class SemanticAnalysis:
    project: Project
    initial: SemanticCheck
    final: SemanticCheck
    corrections: tuple[AppliedCoercion, ...] = ()
    recognizer_used: bool = False

    @property
    def diagnostics(self):
        return self.final.diagnostics


def _has_kind_identity(symbol, specializations):
    """Indica se a classe é kind ou herda de um kind sem depender de roleMixin."""
    if symbol.category != "class":
        return False
    if symbol.node.stereotype == ast.Stereotype.KIND:
        return True
    visited = {symbol.key}
    stack = [symbol]
    while stack:
        current = stack.pop()
        for reference in specializations.get(current.key, ()):
            parent = reference.target
            if parent is None or parent.key in visited or parent.category != "class":
                continue
            if parent.node.stereotype == ast.Stereotype.ROLE_MIXIN:
                continue
            if parent.node.stereotype == ast.Stereotype.KIND:
                return True
            visited.add(parent.key)
            stack.append(parent)
    return False


def _genset_context(project, symbol):
    """Só aceita referências resolvidas, específicas distintas e contexto confirmado.

    Não faz resolução alternativa por nome: evita misturar classes homônimas
    de pacotes diferentes ou ignorar imports ambíguos.
    """
    node = symbol.node
    references = {r.field: r.target for r in project.references if r.source is symbol}
    general = references.get("general")
    specifics = [references.get(f"specifics[{index}]") for index in range(len(node.specifics))]
    if (general is None or len(specifics) < 2 or any(s is None for s in specifics)
            or len({s.key for s in specifics}) != len(specifics)
            or general.category != "class"
            or any(s.category != "class" for s in specifics)):
        return None
    stereotypes = {s.node.stereotype for s in specifics}
    if len(stereotypes) != 1:
        return None
    stereotype = stereotypes.pop()
    if general.node.stereotype == ast.Stereotype.ROLE_MIXIN:
        if stereotype != ast.Stereotype.ROLE:
            return None
        return ast.Stereotype.ROLE_MIXIN
    specializations = project.table.class_specializations()
    if not _has_kind_identity(general, specializations):
        return None
    for specific in specifics:
        parents = specializations.get(specific.key, ())
        if not any(reference.target is general for reference in parents):
            return None
    return stereotype


def check_genset_flags(project):
    """Verificação de marcadores disjoint em gensets homogêneos com contexto confirmado."""
    coverage = ("Marcadores de gensets homogêneos de phase, subkind, role e roleMixin",)
    if project.diagnostics:
        return SemanticCheck(coverage=coverage, blocked=(
            "Verificação local e coerção de gensets adiadas: existem erros das etapas anteriores; não se presume uma AST completa.",
        ))
    issues = []
    blocked = []
    for symbol in project.symbols.values():
        if symbol.category != "genset":
            continue
        stereotype = _genset_context(project, symbol)
        if stereotype is None:
            blocked.append(f"{symbol.package}::{symbol.name}: fora do escopo local ou contexto insuficiente; sem coerção.")
            continue
        if stereotype in {ast.Stereotype.PHASE, ast.Stereotype.SUBKIND} and not symbol.node.is_disjoint:
            issues.append(SemanticIssue("genset_missing_disjoint", symbol))
        elif stereotype == ast.Stereotype.ROLE_MIXIN and not symbol.node.is_disjoint:
            issues.append(SemanticIssue("rolemixin_genset_missing_disjoint", symbol))
        elif stereotype == ast.Stereotype.ROLE and symbol.node.is_disjoint:
            issues.append(SemanticIssue("role_genset_disjoint", symbol))
    return SemanticCheck(issues=tuple(issues), coverage=coverage, blocked=tuple(blocked))


def analyze_semantics(
    project: Project,
    *,
    coerce: bool = False,
    recognizer: Callable[[Project], SemanticCheck] | None = None,
):
    """Executa verificações e, opcionalmente, coerções limitadas e auditáveis.

    Trabalha numa cópia integral: AST, símbolos e referências continuam ligados
    entre si, mas o projeto de entrada e os arquivos originais são preservados.
    O reconhecedor deve ser puro e é executado novamente depois das coerções.
    """
    working = deepcopy(project)

    def evaluate():
        local = check_genset_flags(working)
        if recognizer is None:
            return local
        external = recognizer(working)
        if not isinstance(external, SemanticCheck):
            raise TypeError("O reconhecedor deve retornar SemanticCheck.")
        return SemanticCheck(
            issues=local.issues + external.issues,
            patterns=local.patterns + external.patterns,
            coverage=tuple(dict.fromkeys(local.coverage + external.coverage)),
            blocked=tuple(dict.fromkeys(local.blocked + external.blocked)),
        )

    initial = evaluate()
    corrections = []
    if coerce:
        # Só as operações verificadas e auditáveis de marcadores disjoint são executadas.
        coerced_keys = set()
        for issue in check_genset_flags(working).issues:
            if issue.code not in COERCIBLE_DISJOINT_CODES or issue.subject.key in coerced_keys:
                continue
            node = issue.subject.node
            after = COERCIBLE_DISJOINT_CODES[issue.code]
            corrections.append(AppliedCoercion(
                issue.subject.key, issue.diagnostic(), node.is_disjoint, after,
            ))
            node.is_disjoint = after
            coerced_keys.add(issue.subject.key)
    final = evaluate() if corrections else initial
    return SemanticAnalysis(working, initial, final, tuple(corrections), recognizer is not None)
