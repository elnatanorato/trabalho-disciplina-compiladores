"""Interface de linha de comando do analisador TONTO."""

import argparse

from compilador.packages import load_project
from compilador.reports import render_report


def main(argv=None):
    argument_parser = argparse.ArgumentParser(
        description="Analisador léxico, sintático e semântico para a linguagem TONTO."
    )
    argument_parser.add_argument("paths", nargs="+", metavar="ARQUIVO_OU_PASTA",
                                 help="arquivos .tonto ou pastas (sem busca recursiva)")
    argument_parser.add_argument("--semantic", action="store_true",
                                 help="executa análise semântica dos seis ODPs (subkind, role, phase, relator, mode, roleMixin) e ciclos")
    argument_parser.add_argument("--coerce", action="store_true",
                                 help="com --semantic, aplica coerções de marcadores disjoint em memória e revalida")
    arguments = argument_parser.parse_args(argv)
    if arguments.coerce and not arguments.semantic:
        argument_parser.error("--coerce exige --semantic")
    project = load_project(arguments.paths)
    semantic = None
    if arguments.semantic:
        from compilador.semantic import recognize_patterns
        from compilador.semantic_errors import analyze_semantics

        semantic = analyze_semantics(
            project,
            coerce=arguments.coerce,
            recognizer=recognize_patterns,
        )
    print(render_report(project, semantic=semantic))
    if project.diagnostics or (semantic is not None and semantic.diagnostics):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
