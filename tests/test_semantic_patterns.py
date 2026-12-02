import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from compilador.packages import load_project
from compilador.semantic.relational_patterns import check_relators


MODEL = """package Registro
kind Estudante
kind Instituicao
kind Curso
"""
MEDIATIONS = """
relator Matricula {
    @mediation [1] -- [1] Estudante
    @mediation [1] -- [1] Instituicao
}
"""
MATERIAL = "@material relation Estudante [1] -- estudaEm -- [1] Instituicao\n"


@unittest.skipUnless(
    find_spec("compilador.semantic_errors"),
    "Os resultados estruturados dependem do contrato semântico de Gabriel.",
)
class RelatorPatternTests(unittest.TestCase):
    def project(self, *sources):
        with TemporaryDirectory(prefix="tonto-relator-") as directory:
            paths = []
            for index, source in enumerate(sources):
                path = Path(directory, f"model{index}.tonto")
                path.write_text(source, encoding="utf-8")
                paths.append(path)
            return load_project(paths)

    def check(self, project, *, resolution_codes=()):
        self.assertEqual([item["code"] for item in project.diagnostics], list(resolution_codes))
        return check_relators(project)

    def assert_missing(self, result, code):
        finding, = result.patterns
        self.assertEqual(finding.status, "incompleto")
        self.assertEqual(finding.variant, "mediações")
        self.assertEqual([issue.code for issue in finding.missing], [code])
        self.assertEqual([item["code"] for item in result.diagnostics], [code])

    def assert_blocked(self, result):
        finding, = result.patterns
        self.assertEqual(finding.status, "bloqueado")
        self.assertTrue(finding.blocked)
        self.assertFalse(result.diagnostics)

    def test_two_mediations_and_material_complete_the_pattern(self):
        project = self.project(MODEL + MEDIATIONS + MATERIAL)
        result = self.check(project)
        finding, = result.patterns
        self.assertEqual(finding.pattern, "relator")
        self.assertEqual(finding.subject.key, ("Registro", None, "class", "Matricula"))
        self.assertEqual(finding.variant, "mediações e material")
        self.assertEqual(finding.status, "completo")
        self.assertFalse(result.diagnostics)

    def test_material_can_link_any_pair_when_there_are_more_than_two_mediations(self):
        project = self.project(MODEL + """
relator Matricula {
    @mediation [1] -- [1] Estudante
    @mediation [1] -- [1] Instituicao
    @mediation [1] -- [1] Curso
}
@material relation Curso [1] -- oferecidoPor -- [1] Instituicao
""")
        finding, = self.check(project).patterns
        self.assertEqual(finding.status, "completo")

    def test_relator_without_mediations_is_a_candidate(self):
        self.assert_missing(self.check(self.project(MODEL + "relator Matricula\n")),
                            "relator_missing_mediations")

    def test_one_mediation_is_insufficient_even_with_a_material(self):
        project = self.project(MODEL + MATERIAL + """
relator Matricula {
    @mediation [1] -- [1] Estudante
}
""")
        self.assert_missing(self.check(project), "relator_missing_mediations")

    def test_mediations_without_corresponding_material_are_incomplete(self):
        self.assert_missing(self.check(self.project(MODEL + MEDIATIONS)), "relator_missing_material")

    def test_material_with_only_one_mediated_endpoint_does_not_match(self):
        project = self.project(MODEL + MEDIATIONS +
                               "@material relation Estudante [1] -- frequenta -- [1] Curso\n")
        self.assert_missing(self.check(project), "relator_missing_material")

    def test_mediations_of_another_relator_do_not_supply_missing_mediations(self):
        project = self.project(MODEL + MEDIATIONS + MATERIAL + "relator Contrato\n")
        results = {finding.subject.name: finding for finding in self.check(project).patterns}
        self.assertEqual(results["Matricula"].status, "completo")
        self.assertEqual(results["Contrato"].status, "incompleto")
        self.assertEqual(results["Contrato"].missing[0].code, "relator_missing_mediations")

    def test_relations_can_resolve_participants_from_different_packages(self):
        project = self.project(
            "package Pessoas\nkind Estudante\n",
            "package Escolas\nkind Instituicao\n",
            "package Registro\nimport Pessoas\nimport Escolas\n" + MEDIATIONS,
            "package Vinculos\nimport Pessoas\nimport Escolas\n" + MATERIAL,
        )
        finding, = self.check(project).patterns
        self.assertEqual(finding.status, "completo")

    def test_homonyms_in_another_package_do_not_match(self):
        project = self.project(MODEL + MEDIATIONS,
                               "package Outro\nkind Estudante\nkind Instituicao\n" + MATERIAL)
        self.assert_missing(self.check(project), "relator_missing_material")

    def test_unresolved_participant_blocks_the_candidate(self):
        project = self.project(MODEL + MEDIATIONS.replace("] Instituicao", "] Ausente") + MATERIAL)
        self.assert_blocked(self.check(project, resolution_codes=("unresolved_reference",)))

    def test_ambiguous_material_endpoint_blocks_the_candidate(self):
        project = self.project(
            MODEL + MEDIATIONS,
            "package Outro\nkind Instituicao\n",
            "package Vinculos\nimport Registro\nimport Outro\n" + MATERIAL,
        )
        self.assert_blocked(self.check(project, resolution_codes=("ambiguous_reference",)))

    def test_local_enum_shadowing_material_endpoint_does_not_block_relator(self):
        project = self.project(
            MODEL + MEDIATIONS,
            "package Vinculos\nimport Registro\nenum Instituicao { Ativo1 }\n" + MATERIAL,
        )
        self.assert_missing(self.check(project, resolution_codes=("incompatible_category",)),
                            "relator_missing_material")

    def test_unresolved_extra_mediation_does_not_erase_a_confirmed_pair(self):
        extra = MEDIATIONS.replace("\n}", "\n    @mediation [1] -- [1] Ausente\n}")
        project = self.project(MODEL + extra + MATERIAL)
        finding, = self.check(project, resolution_codes=("unresolved_reference",)).patterns
        self.assertEqual(finding.status, "completo")

    def test_unrelated_unresolved_material_does_not_block_the_candidate(self):
        project = self.project(MODEL + MEDIATIONS,
                               "package Outro\nkind Estudante\nkind Curso\n"
                               "@material relation Estudante [1] -- frequenta -- [1] Ausente\n")
        self.assert_missing(self.check(project, resolution_codes=("unresolved_reference",)),
                            "relator_missing_material")

    def test_external_mediations_and_internal_material_are_also_recognized(self):
        project = self.project("""package Registro
kind Estudante
kind Instituicao {
    @material [1] -- recebe -- [1] Estudante
}
relator Matricula
@mediation relation Estudante [1] -- [1] Matricula
@mediation relation Matricula [1] -- [1] Instituicao
""")
        finding, = self.check(project).patterns
        self.assertEqual(finding.status, "completo")

    def test_recognizer_supplies_results_to_gabriels_analysis(self):
        from compilador.semantic_errors import analyze_semantics

        project = self.project(MODEL + MEDIATIONS + MATERIAL)
        result = analyze_semantics(project, recognizer=check_relators)
        finding, = result.final.patterns
        self.assertTrue(result.recognizer_used)
        self.assertIn("Padrão relator", result.final.coverage)
        self.assertIs(finding.subject, result.project.symbols[finding.subject.key])
        self.assertEqual(finding.status, "completo")
