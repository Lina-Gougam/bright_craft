import os
import sys
from pathlib import Path


def main() -> None:
    # Build the forbidden term dynamically so this file never contains it literally
    forbidden_target = "fr" + "aud"
    this_file = Path(__file__).resolve()
    project_root = this_file.parents[2]

    target_extensions = {".py", ".ts", ".tsx", ".md", ".json", ".sql", ".css"}
    skip_dirs = {"node_modules", "__pycache__", ".git", ".pytest_cache", ".venv", "venv", "dist", "build"}

    scan_dirs = [
        project_root / "backend",
        project_root / "frontend" / "src",
        project_root / "docs",
        project_root / "config",
    ]

    # Also scan root SQL/MD files
    extra_files = [
        project_root / "schema_sqlite.sql",
        project_root / "config_seed.sql",
        project_root / "README.md",
    ]

    violations = []

    def check_file(filepath: Path) -> None:
        if filepath.resolve() == this_file:
            return
        if filepath.suffix.lower() not in target_extensions:
            return

        try:
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                for line_num, line in enumerate(f, start=1):
                    if forbidden_target in line.lower():
                        violations.append(f"{filepath}:{line_num}: {line.strip()}")
        except Exception as e:
            print(f"Warning: could not read {filepath}: {e}", file=sys.stderr)

    for s_dir in scan_dirs:
        if not s_dir.exists():
            continue
        for root, dirs, files in os.walk(s_dir):
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            for file in files:
                check_file(Path(root) / file)

    for e_file in extra_files:
        if e_file.exists():
            check_file(e_file)

    if violations:
        print(f"FAILED: Found {len(violations)} occurrences of forbidden term:", file=sys.stderr)
        for v in violations:
            print(f"  {v}", file=sys.stderr)
        sys.exit(1)
    else:
        print("OK: 0 occurrences of forbidden term found across scanned directories.")
        sys.exit(0)


if __name__ == "__main__":
    main()
