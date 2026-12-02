import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from compilador.packages import load_project
from compilador.semantic.relational_patterns import check_modes, check_relators, check_role_mixins


BASE = "package Cadastro\nkind Pessoa\nkind Empresa\nroleMixin Cliente\n"
EXPLICIT = ("role Individual specializes Pessoa, Cliente\n"
            "role Coletivo specializes Cliente, Empresa\n")
GROUPED = ("role Individual specializes Pessoa\nrole Coletivo specializes Empresa\n"
           "disjoint complete genset Clientes { general Cliente specifics Individual, Coletivo }\n")
MISSING_ROLES = "rolemixin_missing_roles"
SAME_KIND = "rolemixin_same_kind"


@unittest.skipUnless(
    find_spec("compilador.semantic_errors"),
    "Os resultados estruturados dependem do contrato semântico de Gabriel.",
)
class RoleMixinPatternTests(unittest.TestCase):
    def project(self, *sources):
        with TemporaryDirectory(prefix="tonto-rolemixin-") as directory:
            paths = []
            for index, source in enumerate(sources):
                path = Path(directory, f"modelo{index}.tonto")
                path.write_text(source, encoding="utf-8")
                paths.append(path)
            return load_project(paths)

    def check(self, *sources, resolution_codes=()):
        project = self.project(*sources)
        self.assertEqual([item["code"] for item in project.diagnostics], list(resolution_codes))
        return check_role_mixins(project)

    def assert_missing(self, result, code):
        finding, = result.patterns
        self.assertEqual(finding.status, "incompleto")
        self.assertEqual([issue.code for issue in finding.missing], [code])
        self.assertEqual([item["code"] for item in result.diagnostics], [code])

    def assert_blocked(self, result, reason):
        finding, = result.patterns
        self.assertEqual(finding.status, "bloqueado")
        self.assertIn(reason, finding.blocked)
        self.assertFalse(result.diagnostics)

    def test_two_roles_with_distinct_kinds_and_different_parent_order(self):
        finding, = self.check(BASE + EXPLICIT).patterns
        self.assertEqual(finding.pattern, "roleMixin")
        self.assertEqual(finding.status, "completo")
        self.assertEqual(finding.variant, "especialização explícita")

    def test_two_roles_with_the_same_kind_are_incomplete(self):
        self.assert_missing(self.check(BASE + EXPLICIT.replace("Cliente, Empresa", "Cliente, Pessoa")),
                            SAME_KIND)

    def test_one_role_with_two_kinds_does_not_count_as_two_roles(self):
        self.assert_missing(self.check(BASE + "role Individual specializes Pessoa, Empresa, Cliente\n"),
                            MISSING_ROLES)

    def test_mixin_without_associated_roles_is_incomplete(self):
        self.assert_missing(self.check(BASE + "role Individual specializes Pessoa\n"), MISSING_ROLES)

    def test_roles_of_another_mixin_do_not_complete_this_mixin(self):
        result = self.check(BASE + "roleMixin Fornecedor\n" + EXPLICIT.replace("Cliente", "Fornecedor"))
        findings = {finding.subject.name: finding for finding in result.patterns}
        self.assertEqual(findings["Fornecedor"].status, "completo")
        self.assertEqual(findings["Cliente"].missing[0].code, MISSING_ROLES)

    def test_indirect_kind_is_found_through_resolved_ancestors(self):
        finding, = self.check(BASE + "subkind Adulto specializes Pessoa\n"
                              + EXPLICIT.replace("specializes Pessoa,", "specializes Adulto,")).patterns
        self.assertEqual(finding.status, "completo")

    def test_imported_kinds_with_the_same_name_are_distinct_symbols(self):
        finding, = self.check(
            "package Pessoas\nkind Entidade",
            "package Empresas\nkind Entidade",
            "package Registro\nroleMixin Cliente",
            "package Individuais\nimport Pessoas\nimport Registro\n"
            "role Individual specializes Entidade, Cliente",
            "package Coletivos\nimport Empresas\nimport Registro\n"
            "role Coletivo specializes Cliente, Entidade",
        ).patterns
        self.assertEqual(finding.status, "completo")
        self.assertEqual(finding.subject.package, "Registro")

    def test_unresolved_kind_ancestor_blocks_without_duplicate_diagnostics(self):
        result = self.check(BASE + "subkind Adulto specializes Ausente\n"
                            + EXPLICIT.replace("specializes Pessoa,", "specializes Adulto,"),
                            resolution_codes=("unresolved_reference",))
        self.assert_blocked(result, "kinds")

    def test_circular_ancestry_does_not_loop_or_supply_a_kind(self):
        self.assert_missing(self.check(BASE + """
subkind Alfa specializes Beta
subkind Beta specializes Alfa
role Individual specializes Alfa, Cliente
role Coletivo specializes Empresa, Cliente
"""), SAME_KIND)

    def test_role_cannot_obtain_a_kind_from_the_mixin_association(self):
        self.assert_missing(self.check(BASE.replace("roleMixin Cliente", "roleMixin Cliente specializes Pessoa")
                                        + "role Individual specializes Cliente\n"
                                        + "role Coletivo specializes Cliente, Empresa\n"),
                            SAME_KIND)

    def test_genset_with_resolved_roles_and_distinct_kinds_is_a_variant(self):
        finding, = self.check(BASE + GROUPED).patterns
        self.assertEqual(finding.status, "completo")
        self.assertEqual(finding.variant, "genset")

    def test_genset_does_not_replace_the_distinct_kind_requirement(self):
        self.assert_missing(self.check(BASE + GROUPED.replace("specializes Empresa", "specializes Pessoa")),
                            SAME_KIND)

    def test_genset_and_specialization_do_not_double_count_the_same_role(self):
        result = self.check(BASE + "role Individual specializes Pessoa, Empresa, Cliente\n"
                            "genset Clientes { general Cliente specifics Individual, Individual }\n")
        self.assert_missing(result, MISSING_ROLES)
        both = self.check(BASE + EXPLICIT + GROUPED[GROUPED.index("disjoint"):])
        finding, = both.patterns
        self.assertEqual(finding.status, "completo")
        self.assertEqual(finding.variant, "especialização explícita")

    def test_genset_with_non_role_specifics_does_not_create_associations(self):
        self.assert_missing(self.check(BASE + GROUPED.replace("specifics Individual, Coletivo",
                                                             "specifics Individual, Coletivo, Pessoa")),
                            MISSING_ROLES)

    def test_genset_does_not_override_an_explicit_association_to_another_mixin(self):
        result = self.check(BASE + "roleMixin Fornecedor\n"
                            + GROUPED.replace("Coletivo specializes Empresa",
                                              "Coletivo specializes Empresa, Fornecedor"))
        self.assertEqual({item.subject.name: item.missing[0].code for item in result.patterns},
                         {"Cliente": MISSING_ROLES, "Fornecedor": MISSING_ROLES})

    def test_genset_must_not_create_an_inverse_inheritance_link(self):
        result = self.check(BASE.replace("roleMixin Cliente", "roleMixin Cliente specializes Coletivo")
                            + GROUPED)
        self.assert_missing(result, MISSING_ROLES)

    def test_genset_specific_reference_can_block_only_its_mixin(self):
        result = self.check(BASE + "roleMixin Outro\n"
                            + GROUPED.replace("specifics Individual, Coletivo", "specifics Individual, Ausente"),
                            resolution_codes=("unresolved_reference",))
        findings = {finding.subject.name: finding for finding in result.patterns}
        self.assertEqual(findings["Cliente"].status, "bloqueado")
        self.assertEqual(findings["Outro"].status, "incompleto")
        self.assertEqual([item["code"] for item in result.diagnostics], [MISSING_ROLES])

    def test_ambiguous_mixin_reference_in_specialization_is_not_a_confirmed_link(self):
        result = self.check(
            BASE + "role Individual specializes Pessoa, Cliente",
            "package Outro\nroleMixin Cliente",
            "package Ligacoes\nimport Cadastro\nimport Outro\n"
            "role Coletivo specializes Empresa, Cliente",
            resolution_codes=("ambiguous_reference",),
        )
        self.assertEqual([finding.status for finding in result.patterns], ["bloqueado", "bloqueado"])
        self.assertFalse(result.diagnostics)

    def test_ambiguity_between_other_mixins_cannot_supply_a_distinct_kind(self):
        result = self.check(
            "package Cadastro\nimport Primeiro\nimport Segundo\nkind Pessoa\nroleMixin Cliente\n"
            "role Individual specializes Pessoa, Cliente, Alternativo\n"
            "role Coletivo specializes Pessoa, Cliente",
            "package Primeiro\nroleMixin Alternativo",
            "package Segundo\nroleMixin Alternativo",
            resolution_codes=("ambiguous_reference",),
        )
        findings = {finding.subject.package: finding for finding in result.patterns}
        cliente = findings["Cadastro"]
        self.assertEqual(cliente.status, "incompleto")
        self.assertEqual([issue.code for issue in cliente.missing], [SAME_KIND])
        self.assertEqual([item["code"] for item in result.diagnostics], [SAME_KIND])
        self.assertEqual(findings["Primeiro"].status, "bloqueado")
        self.assertEqual(findings["Segundo"].status, "bloqueado")

    def test_ambiguity_that_could_supply_a_distinct_kind_still_blocks(self):
        result = self.check(
            "package Cadastro\nimport Primeiro\nimport Segundo\nkind Pessoa\nroleMixin Cliente\n"
            "role Individual specializes Pessoa, Cliente, Alternativo\n"
            "role Coletivo specializes Pessoa, Cliente",
            "package Primeiro\nkind Alternativo",
            "package Segundo\nroleMixin Alternativo",
            resolution_codes=("ambiguous_reference",),
        )
        cliente = next(finding for finding in result.patterns if finding.subject.name == "Cliente")
        self.assertEqual(cliente.status, "bloqueado")
        self.assertIn("kinds", cliente.blocked)
        self.assertFalse(result.diagnostics)

    def test_incompatible_local_type_does_not_block_an_imported_homonymous_mixin(self):
        result = self.check(
            BASE,
            "package Outro\nimport Cadastro\nenum Cliente { Ativo1 }\n"
            "role Avulso specializes Pessoa, Cliente",
            resolution_codes=("incompatible_category",),
        )
        self.assert_missing(result, MISSING_ROLES)

    def test_all_three_recognizers_revalidate_against_the_coerced_copy(self):
        from compilador.semantic_errors import SemanticCheck, analyze_semantics

        project = self.project(BASE + EXPLICIT + """
genset Fases where Jovem, Adulta specializes Pessoa
phase Jovem specializes Pessoa
phase Adulta specializes Pessoa
mode Perfil {
    @characterization [1] -- [1] Pessoa
    @externalDependence [1] -- [1] Empresa
}
relator Vendas {
    @mediation [1] -- [1] Pessoa
    @mediation [1] -- [1] Empresa
}
@material relation Pessoa [1] -- compra -- [1] Empresa
""")
        calls = []

        def recognize(working):
            calls.append(working)
            checks = (check_relators(working), check_modes(working), check_role_mixins(working))
            return SemanticCheck(patterns=tuple(finding for check in checks for finding in check.patterns))

        self.assertFalse(project.diagnostics)
        analysis = analyze_semantics(project, coerce=True, recognizer=recognize)
        self.assertEqual(len(calls), 2)
        self.assertIs(calls[0], analysis.project)
        self.assertIs(calls[1], analysis.project)
        self.assertEqual(len(analysis.corrections), 1)
        self.assertEqual({(finding.pattern, finding.status) for finding in analysis.final.patterns},
                         {("relator", "completo"), ("mode", "completo"), ("roleMixin", "completo")})
        for finding in analysis.final.patterns:
            self.assertIs(finding.subject, analysis.project.symbols[finding.subject.key])
            self.assertIsNot(finding.subject, project.symbols[finding.subject.key])
