"""Command-line entry point for reproducible publication figure packages."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Callable

from .contract import (
    BACKENDS,
    PROFILE_NAMES,
    BuildContext,
    FigureSpecError,
    OptionalCapabilityError,
    PublicationIssue,
    dump_yaml,
    has_blocking_issues,
    load_spec,
    manifest_payload,
    prepare_package,
    resolve_backend,
)


def _builder_for(backend: str) -> Callable[[BuildContext], object]:
    if backend == "matplotlib":
        from .matplotlib_backend import build
    elif backend == "drawio":
        from .drawio_backend import build
    elif backend == "svg":
        from .svg_backend import build
    else:
        raise FigureSpecError(f"Unsupported backend: {backend}")
    return build


def _qa_module():
    from .qa import load_manifest, run_qa, write_qa_reports

    return load_manifest, run_qa, write_qa_reports


def build(args: argparse.Namespace) -> int:
    spec_path = args.spec.resolve()
    spec = load_spec(spec_path)
    profile = args.profile or spec.get("profile", "journal_double")
    if profile not in PROFILE_NAMES:
        raise FigureSpecError(f"Unsupported profile: {profile}")
    backend = resolve_backend(spec, args.backend)
    if backend not in BACKENDS - {"auto"}:
        raise FigureSpecError(f"Unsupported backend: {backend}")
    context = BuildContext(
        spec=spec,
        spec_path=spec_path,
        output_dir=args.output.resolve(),
        profile=profile,
        backend=backend,
        publication=args.publication,
    )
    provenance = prepare_package(context)
    result = _builder_for(backend)(context)
    manifest = manifest_payload(context, result, provenance)
    manifest_path = context.output_dir / "figure_manifest.yaml"
    dump_yaml(manifest_path, manifest)

    _, run_qa, write_qa_reports = _qa_module()
    issues = [*result.issues, *run_qa(context.output_dir, manifest, context.publication)]
    write_qa_reports(context.qa_dir, issues, manifest)
    print(f"package={context.output_dir} backend={backend} issues={len(issues)}")
    return 1 if args.publication and has_blocking_issues(issues) else 0


def qa(args: argparse.Namespace) -> int:
    manifest_path = args.manifest.resolve()
    load_manifest, run_qa, write_qa_reports = _qa_module()
    manifest = load_manifest(manifest_path)
    package_dir = manifest_path.parent
    issues = run_qa(package_dir, manifest, args.publication)
    write_qa_reports(package_dir / "qa", issues, manifest)
    print(f"package={package_dir} issues={len(issues)}")
    return 1 if args.publication and has_blocking_issues(issues) else 0


def capabilities(_: argparse.Namespace) -> int:
    from .office_adapter import detect_office_adapter

    capabilities = {"yaml": False, "matplotlib": False, "pillow": False, "pypdf": False}
    try:
        import yaml  # noqa: F401

        capabilities["yaml"] = True
    except ImportError:
        pass
    try:
        import matplotlib  # noqa: F401

        capabilities["matplotlib"] = True
    except ImportError:
        pass
    try:
        import PIL  # noqa: F401

        capabilities["pillow"] = True
    except ImportError:
        pass
    try:
        import pypdf  # noqa: F401

        capabilities["pypdf"] = True
    except ImportError:
        pass
    capabilities["office_adapter"] = detect_office_adapter()
    print(json.dumps(capabilities, sort_keys=True))
    return 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)

    build_parser = commands.add_parser("build", help="Build a figure package from a YAML FigureSpec.")
    build_parser.add_argument("--spec", required=True, type=Path)
    build_parser.add_argument("--output", required=True, type=Path)
    build_parser.add_argument("--profile", choices=sorted(PROFILE_NAMES))
    build_parser.add_argument("--backend", choices=sorted(BACKENDS))
    build_parser.add_argument("--publication", action="store_true")
    build_parser.set_defaults(handler=build)

    qa_parser = commands.add_parser("qa", help="Run publication QA against an existing manifest.")
    qa_parser.add_argument("--manifest", required=True, type=Path)
    qa_parser.add_argument("--publication", action="store_true")
    qa_parser.set_defaults(handler=qa)

    capability_parser = commands.add_parser("capabilities", help="Report optional local renderer capabilities.")
    capability_parser.set_defaults(handler=capabilities)
    return root


def main() -> int:
    args = parser().parse_args()
    try:
        return args.handler(args)
    except (FigureSpecError, OptionalCapabilityError, ValueError) as exc:
        print(f"error: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
