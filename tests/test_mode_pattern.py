import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from compilador.packages import load_project
from compilador.semantic.relational_patterns import check_modes, check_relators


MODEL = "package Cadastro\nkind Pessoa\nkind Documento\n"
CHARACTERIZATION = "@characterization [1] -- [1] Pessoa"
EXTERNAL_DEPENDENCE = "@externalDependence [1] -- [1] Documento"
MISSING_CHARACTERIZATION = "mode_missing_characterization"
MISSING_EXTERNAL_DEPENDENCE = "mode_missing_external_dependence"


def mode(name, *relations):
    if not relations:
        return f"mode {name}\n"
    return f"mode {name} {{\n" + "\n".join(relations) + "\n}\n"


@unittest.skipUnless(
    find_spec("compilador.semantic_errors"),
    "Os resultados estruturados dependem do contrato semântico de Gabriel.",
)
class ModePatternTests(unittest.TestCase):
    def project(self, *sources):
        with TemporaryDirectory(prefix="tonto-mode-") as directory:
            paths = []
            for index, source in enumerate(sources):
                path = Path(directory, f"modelo{index}.tonto")
                path.write_text(source, encoding="utf-8")
                paths.append(path)
            return load_project(paths)

    def check(self, project, *, resolution_codes=()):
        self.assertEqual([item["code"] for item in project.diagnostics], list(resolution_codes))
        return check_modes(project)

    def assert_missing(self, result, *codes):
        finding, = result.patterns
        self.assertEqual(finding.status, "incompleto")
        self.assertEqual([issue.code for issue in finding.missing], list(codes))
        self.assertEqual([item["code"] for item in result.diagnostics], list(codes))

    def test_internal_characterization_and_dependence_complete_the_mode(self):
        project = self.project(MODEL + mode("Perfil", CHARACTERIZATION, EXTERNAL_DEPENDENCE))
        result = self.check(project)
        finding, = result.patterns
        self.assertEqual(finding.pattern, "mode")
        self.assertEqual(finding.subject.key, ("Cadastro", None, "class", "Perfil"))
        self.assertEqual(finding.status, "completo")
        self.assertFalse(result.diagnostics)

    def test_mode_without_characterization(self):
        project = self.project(MODEL + mode("Perfil", EXTERNAL_DEPENDENCE))
        self.assert_missing(self.check(project), MISSING_CHARACTERIZATION)

    def test_mode_without_external_dependence(self):
        project = self.project(MODEL + mode("Perfil", CHARACTERIZATION))
        self.assert_missing(self.check(project), MISSING_EXTERNAL_DEPENDENCE)

    def test_mode_without_either_relationship(self):
        project = self.project(MODEL + mode("Perfil"))
        self.assert_missing(self.check(project), MISSING_CHARACTERIZATION, MISSING_EXTERNAL_DEPENDENCE)

    def test_relationships_of_other_classes_do_not_complete_the_mode(self):
        project = self.project(MODEL + mode("Perfil") + """
kind Grupo {
    @characterization [1] -- [1] Pessoa
    @externalDependence [1] -- [1] Documento
}
""")
        self.assert_missing(self.check(project), MISSING_CHARACTERIZATION, MISSING_EXTERNAL_DEPENDENCE)

    def test_external_relationships_work_with_mode_at_the_source(self):
        project = self.project(MODEL + mode("Perfil") + """
@characterization relation Perfil [1] -- descreve -- [1] Pessoa
@externalDependence relation Perfil [1] -- dependeDe -- [1] Documento
""")
        finding, = self.check(project).patterns
        self.assertEqual(finding.status, "completo")

    def test_relationships_that_end_at_the_mode_do_not_count(self):
        project = self.project(MODEL + mode("Perfil") + """
@characterization relation Pessoa [1] -- descreve -- [1] Perfil
@externalDependence relation Documento [1] -- dependeDe -- [1] Perfil
""")
        self.assert_missing(self.check(project), MISSING_CHARACTERIZATION, MISSING_EXTERNAL_DEPENDENCE)

    def test_mixed_relationships_can_use_mode_and_targets_from_imports(self):
        project = self.project(
            "package Pessoas\nkind Pessoa\n",
            "package Arquivo\nkind Documento\n",
            "package Cadastro\nimport Pessoas\n" + mode("Perfil", CHARACTERIZATION),
            "package Ligacoes\nimport Cadastro\nimport Arquivo\n"
            "@externalDependence relation Perfil [1] -- dependeDe -- [1] Documento\n",
        )
        finding, = self.check(project).patterns
        self.assertEqual(finding.status, "completo")

    def test_external_relationship_uses_only_the_resolved_homonym(self):
        project = self.project(
            MODEL + mode("Perfil", CHARACTERIZATION),
            "package Outro\nimport Cadastro\n" + mode("Perfil", CHARACTERIZATION),
            "package Externo\nimport Outro\nkind Credencial\n"
            "@externalDependence relation Perfil [1] -- usa -- [1] Credencial\n",
        )
        findings = {finding.subject.package: finding for finding in self.check(project).patterns}
        self.assertEqual(findings["Outro"].status, "completo")
        self.assertEqual(findings["Cadastro"].status, "incompleto")
        self.assertEqual([issue.code for issue in findings["Cadastro"].missing],
                         [MISSING_EXTERNAL_DEPENDENCE])

    def test_unresolved_required_target_blocks_without_a_duplicate_diagnostic(self):
        project = self.project(MODEL + mode(
            "Perfil", CHARACTERIZATION, "@externalDependence [1] -- [1] Ausente",
        ))
        result = self.check(project, resolution_codes=("unresolved_reference",))
        finding, = result.patterns
        self.assertEqual(finding.status, "bloqueado")
        self.assertIn("@externalDependence", finding.blocked)
        self.assertFalse(result.diagnostics)

    def test_ambiguous_external_source_blocks_only_the_candidate_modes(self):
        project = self.project(
            MODEL + mode("Perfil", EXTERNAL_DEPENDENCE) + mode("CadastroVazio"),
            "package Outro\nimport Cadastro\n" + mode("Perfil", EXTERNAL_DEPENDENCE),
            "package Ligacoes\nimport Cadastro\nimport Outro\n"
            "@characterization relation Perfil [1] -- descreve -- [1] Pessoa\n",
        )
        result = self.check(project, resolution_codes=("ambiguous_reference",))
        findings = {(finding.subject.package, finding.subject.name): finding.status
                    for finding in result.patterns}
        self.assertEqual(findings, {
            ("Cadastro", "Perfil"): "bloqueado",
            ("Outro", "Perfil"): "bloqueado",
            ("Cadastro", "CadastroVazio"): "incompleto",
        })
        self.assertEqual([item["code"] for item in result.diagnostics],
                         [MISSING_CHARACTERIZATION, MISSING_EXTERNAL_DEPENDENCE])

    def test_incompatible_local_origin_does_not_block_an_imported_mode(self):
        project = self.project(
            MODEL + mode("Perfil", EXTERNAL_DEPENDENCE),
            "package Ligacoes\nimport Cadastro\nenum Perfil {Ativo1}\n"
            "@characterization relation Perfil [1] -- descreve -- [1] Pessoa\n",
        )
        self.assert_missing(self.check(project, resolution_codes=("incompatible_category",)),
                            MISSING_CHARACTERIZATION)

    def test_each_mode_uses_its_own_confirmed_relationships(self):
        project = self.project(
            MODEL + mode("Completo", CHARACTERIZATION, EXTERNAL_DEPENDENCE,
                         "@characterization [1] -- [1] Ausente")
            + mode("Parcial", CHARACTERIZATION)
            + mode("Vazio"),
        )
        findings = {finding.subject.name: finding.status for finding in self.check(
            project, resolution_codes=("unresolved_reference",),
        ).patterns}
        self.assertEqual(findings, {"Completo": "completo", "Parcial": "incompleto",
                                    "Vazio": "incompleto"})

    def test_mode_and_relator_use_the_copied_project_after_coercion(self):
        from compilador.semantic_errors import SemanticCheck, analyze_semantics

        project = self.project(MODEL + mode("Perfil", CHARACTERIZATION, EXTERNAL_DEPENDENCE) + """
kind PessoaFisica
phase Jovem specializes PessoaFisica
phase Adulta specializes PessoaFisica
genset Fases where Jovem, Adulta specializes PessoaFisica

relator CadastroAtivo {
    @mediation [1] -- [1] Pessoa
    @mediation [1] -- [1] Documento
}
@material relation Pessoa [1] -- usa -- [1] Documento
""")
        checks = []

        def recognize(working):
            relators = check_relators(working)
            modes = check_modes(working)
            checks.append((relators, modes))
            return SemanticCheck(patterns=relators.patterns + modes.patterns,
                                 coverage=relators.coverage + modes.coverage)

        self.assertFalse(project.diagnostics)
        analysis = analyze_semantics(project, coerce=True, recognizer=recognize)
        self.assertTrue(analysis.recognizer_used)
        self.assertEqual(len(checks), 2)
        self.assertEqual(len(analysis.corrections), 1)
        self.assertFalse(analysis.diagnostics)
        self.assertEqual([finding.status for finding in analysis.final.patterns],
                         ["completo", "completo"])
        for initial, final in zip(analysis.initial.patterns, analysis.final.patterns, strict=True):
            self.assertIsNot(initial, final)
            self.assertIs(final.subject, analysis.project.symbols[final.subject.key])
            self.assertIsNot(final.subject, project.symbols[final.subject.key])
