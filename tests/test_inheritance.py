import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from compilador import ast
from compilador.lex import tokenize
from compilador.packages import load_project
from compilador.reports import render_report
from compilador.semantic.patterns import class_ancestors, detect_cycle, subkind_role_phase_pattern
from compilador.syntax import parse_code


class InheritanceTests(unittest.TestCase):
    def project(self, *sources):
        with TemporaryDirectory(prefix="tonto-heranca-") as directory:
            paths = []
            for index, source in enumerate(sources):
                path = Path(directory, f"modelo{index}.tonto")
                path.write_text(source, encoding="utf-8")
                paths.append(path)
            return load_project(paths)

    def output(self, check, project):
        output = StringIO()
        with redirect_stdout(output):
            check(project)
        return output.getvalue().splitlines()

    def test_parser_keeps_all_parents_in_order_and_preserves_members(self):
        result = parse_code("""kind Pessoa
kind Empresa
roleMixin Cliente
role Individual specializes Pessoa, Cliente {
    idade : number
    @material [1] -- compra -- [1] Empresa
}
role Coletivo specializes Cliente, Empresa, Pessoa
role Simples specializes Pessoa
datatype Medida specializes number
""")
        self.assertFalse(result.diagnostics)
        classes = {node.name: node for node in result.tree.instructions if isinstance(node, ast.DeclClass)}
        self.assertEqual(classes["Pessoa"].specializes, [])
        self.assertEqual(classes["Simples"].specializes, ["Pessoa"])
        self.assertEqual(classes["Individual"].specializes, ["Pessoa", "Cliente"])
        self.assertEqual(classes["Coletivo"].specializes, ["Cliente", "Empresa", "Pessoa"])
        self.assertEqual(classes["Individual"].attributes[0].name, "idade")
        self.assertEqual(classes["Individual"].relations[0].name, "Empresa")
        self.assertEqual(result.tree.instructions[-1].specializes, "number")

    def test_numbered_class_names_work_in_declarations_and_references(self):
        project = self.project("""package Registro
kind Pessoa1
subkind Pessoa2 specializes Pessoa1 {
    portador : Pessoa1
    @characterization [1] -- [1] Pessoa1
}
subkind Pessoa3 specializes Pessoa1
@material relation Pessoa2 [1] -- conhece -- [1] Pessoa3
disjoint genset FormaCurta where Pessoa2, Pessoa3 specializes Pessoa1
disjoint genset FormaLonga { general Pessoa1 specifics Pessoa3, Pessoa2 }
""")
        self.assertFalse(project.diagnostics)
        self.assertTrue(all(reference.target is not None for reference in project.references))
        numbered, = project.table.lookup("Pessoa1", "Registro", category="class")
        self.assertEqual((numbered.line, numbered.column), (2, 6))

    def test_numbered_instances_keep_lexical_type_and_enum_usage(self):
        self.assertEqual([token.type for token in tokenize("Pessoa1 ativo2")],
                         ["ID_INSTANCE", "ID_INSTANCE"])
        result = parse_code("enum Estado { Ativo1, inativo2 }")
        self.assertFalse(result.diagnostics)
        self.assertEqual(result.tree.instructions[0].variances, ["Ativo1", "inativo2"])
        for source in ("kind pessoa1", "package Registro1", "import Registro1"):
            with self.subTest(source=source):
                self.assertEqual([item["code"] for item in parse_code(source).diagnostics],
                                 ["unexpected_token"])

    def test_invalid_numbered_declarations_do_not_create_duplicate_prefixes(self):
        project = self.project("package Registro\nkind Pessoa1a\nkind Pessoa1b\nkind Pessoa1")
        self.assertIn("unexpected_token", [item["code"] for item in project.diagnostics])
        self.assertNotIn("duplicate_declaration", [item["code"] for item in project.diagnostics])
        classes = project.table.symbols_in_package("Registro", category="class")
        self.assertEqual([(symbol.name, symbol.line) for symbol in classes], [("Pessoa1", 4)])

    def test_invalid_numbered_parent_does_not_resolve_to_valid_prefix(self):
        project = self.project(
            "package Registro\nkind Pessoa1\nrole Atleta specializes Pessoa1a\nkind Empresa2",
        )
        self.assertIn("unexpected_token", [item["code"] for item in project.diagnostics])
        self.assertFalse(any(ref.source.name == "Atleta" and ref.name == "Pessoa1"
                             for ref in project.references))
        self.assertTrue(project.table.lookup("Empresa2", "Registro", category="class"))

    def test_parents_resolve_in_original_order_with_scope_and_legacy_field(self):
        project = self.project(
            "package Cadastro\nimport Externo\nkind Pessoa\n"
            "role Registro specializes Pessoa, Titular, Cliente\nrole Simples specializes Pessoa\n"
            "roleMixin Cliente",
            "package Externo\nkind Pessoa\nkind Titular",
        )
        self.assertFalse(project.diagnostics)
        registration, = project.table.lookup("Registro", "Cadastro", category="class")
        simple, = project.table.lookup("Simples", "Cadastro", category="class")
        refs = project.table.class_specializations()
        self.assertEqual([(ref.field, ref.target.package, ref.target.name)
                          for ref in refs[registration.key]], [
            ("specializes[0]", "Cadastro", "Pessoa"),
            ("specializes[1]", "Externo", "Titular"),
            ("specializes[2]", "Cadastro", "Cliente"),
        ])
        single, = refs[simple.key]
        self.assertEqual(single.field, "specializes")
        self.assertEqual(single.target.key, refs[registration.key][0].target.key)
        self.assertIn("especializa: Pessoa, Titular, Cliente", render_report(project))

    def test_each_mother_keeps_its_resolution_diagnostic(self):
        project = self.project(
            """package Cadastro
import Primeiro
import Segundo
kind Pessoa
enum Estado { Ativo1 }
role Registro specializes Pessoa, Ausente, Disputada, Estado
""",
            "package Primeiro\nkind Disputada",
            "package Segundo\nkind Disputada",
        )
        self.assertEqual([item["code"] for item in project.diagnostics], [
            "unresolved_reference", "ambiguous_reference", "incompatible_category",
        ])
        registration, = project.table.lookup("Registro", "Cadastro", category="class")
        self.assertEqual([ref.target.name if ref.target else None
                          for ref in project.table.class_specializations()[registration.key]],
                         ["Pessoa", None, None, None])
        self.assertEqual(self.output(detect_cycle, project), [])

    def test_reports_self_cycles_and_cycles_with_two_or_three_classes(self):
        project = self.project("""package Base
subkind Alfa specializes Alfa
subkind Beta specializes Gama
subkind Gama specializes Beta
subkind Um specializes Dois
subkind Dois specializes Tres
subkind Tres specializes Um
""")
        self.assertFalse(project.diagnostics)
        self.assertEqual(self.output(detect_cycle, project), [
            "ciclo detectado: Alfa -> Alfa", "ciclo detectado: Beta -> Gama -> Beta",
            "ciclo detectado: Um -> Dois -> Tres -> Um",
        ])

    def test_resolved_cycle_crosses_package_boundaries(self):
        project = self.project("package Primeiro\nimport Segundo\nsubkind Alfa specializes Beta",
                               "package Segundo\nimport Primeiro\nsubkind Beta specializes Alfa")
        self.assertFalse(project.diagnostics)
        self.assertEqual(self.output(detect_cycle, project), [
            "ciclo detectado: Primeiro::Alfa -> Segundo::Beta -> Primeiro::Alfa",
        ])

    def test_circular_imports_and_homonyms_without_inheritance_cycles(self):
        project = self.project(
            "package Primeiro\nimport Segundo\nkind Pessoa\nsubkind Jovem specializes Outro",
            "package Segundo\nimport Primeiro\nkind Pessoa\nsubkind Outro specializes Pessoa",
        )
        self.assertFalse(project.diagnostics)
        self.assertEqual(self.output(detect_cycle, project), [])

    def test_homonyms_do_not_hide_a_cycle_in_another_package(self):
        project = self.project("package Primeiro\nkind Alfa\nkind Beta",
                               "package Segundo\nsubkind Alfa specializes Beta\nsubkind Beta specializes Alfa")
        self.assertFalse(project.diagnostics)
        self.assertEqual(self.output(detect_cycle, project), ["ciclo detectado: Alfa -> Beta -> Alfa"])

    def test_cycle_through_second_mother_coexists_with_a_valid_chain(self):
        project = self.project("""package Base
kind Pessoa
subkind Saudavel specializes Pessoa
subkind Alfa specializes Pessoa, Beta
subkind Beta specializes Alfa
""")
        self.assertFalse(project.diagnostics)
        self.assertEqual(self.output(detect_cycle, project), ["ciclo detectado: Alfa -> Beta -> Alfa"])
        alfa, = project.table.lookup("Alfa", "Base", category="class")
        ancestors = class_ancestors(alfa, project.table.class_specializations())
        self.assertEqual([ancestor.name for ancestor in ancestors], ["Pessoa", "Beta"])

    def test_diamond_reuses_ancestor_without_a_cycle(self):
        project = self.project("""package Base
kind Pessoa
subkind Alfa specializes Pessoa
subkind Beta specializes Pessoa
role Cliente specializes Alfa, Beta
""")
        self.assertFalse(project.diagnostics)
        self.assertEqual(self.output(detect_cycle, project), [])
        role, = project.table.lookup("Cliente", "Base", category="class")
        ancestors = class_ancestors(role, project.table.class_specializations())
        self.assertEqual([ancestor.name for ancestor in ancestors], ["Alfa", "Pessoa", "Beta"])

    def test_elnatans_role_and_genset_checks_accept_kind_at_either_position(self):
        project = self.project("""package Base
kind Pessoa
roleMixin Cliente
role Individual specializes Cliente, Pessoa
role Coletivo specializes Pessoa, Cliente
genset Papeis where Individual, Coletivo specializes Pessoa
""")
        self.assertFalse(project.diagnostics)
        self.assertEqual(self.output(subkind_role_phase_pattern, project), [])

    def test_phases_of_independent_homonymous_mothers_are_not_sisters(self):
        project = self.project("package Primeiro\nkind Pessoa\nphase Jovem specializes Pessoa",
                               "package Segundo\nkind Pessoa\nphase Adulta specializes Pessoa")
        self.assertFalse(project.diagnostics)
        self.assertEqual(self.output(subkind_role_phase_pattern, project), [
            "Jovem deve ter pelo menos uma irmã", "Adulta deve ter pelo menos uma irmã",
        ])

    def test_genset_with_no_resolved_specifics_reports_without_raising(self):
        project = self.project("package Base\nkind Pessoa\ngenset Fases where Ausente specializes Pessoa")
        self.assertEqual([item["code"] for item in project.diagnostics], ["unresolved_reference"])
        self.assertEqual(self.output(subkind_role_phase_pattern, project),
                         ["Fases deve ter pelo menos um specifics"])
