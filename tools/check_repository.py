"""Fail on private tracked files, known secret shapes and broken local assets."""

import ast
import json
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

from dotenv import dotenv_values
import yaml


ROOT = Path(__file__).resolve().parents[1]
SECRET_PATTERNS = (
    re.compile(r"\b[0-9]{6,15}:[A-Za-z0-9_-]{30,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)


def check():
    result = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True)
    tracked = [Path(item) for item in result.stdout.decode().split("\0") if item]
    if not tracked:
        raise RuntimeError("Stage the intended files before running repository checks")
    errors = []
    private = dotenv_values(ROOT / ".env") if (ROOT / ".env").is_file() else {}
    private_values = [
        private[key]
        for key in (
            "APP_SECRET_KEY",
            "APP_ADMIN_PASSWORD",
            "DATA_ENCRYPTION_KEY",
            "CRON_SECRET",
            "IUH_PASSWORD",
            "TELEGRAM_BOT_TOKEN",
            "SMTP_APP_PASSWORD",
            "BREVO_API_KEY",
        )
        if private.get(key)
    ]
    for relative in tracked:
        name = relative.as_posix()
        if (
            (relative.name.startswith(".env") and relative.name != ".env.example")
            or relative.suffix in {".db", ".sqlite", ".sqlite3", ".log", ".pyc"}
            or relative.parts[0] in {"data", ".venv", ".venv-ci", "__pycache__", "htmlcov"}
        ):
            errors.append(f"Private/generated file is tracked: {name}")
        path = ROOT / relative
        if path.suffix in {".py", ".js", ".html", ".md", ".txt", ".yml", ".yaml", ".toml", ".example"}:
            text = path.read_text(encoding="utf-8-sig")
            if any(pattern.search(text) for pattern in SECRET_PATTERNS):
                errors.append(f"Possible credential in: {name}")
            if any(value in text for value in private_values):
                errors.append(f"A private .env value appears in: {name}")
            if path.suffix == ".py":
                tree = ast.parse(text, filename=name)
                if relative.parts[0] not in {"tools", "tests"}:
                    for node in ast.walk(tree):
                        imports = isinstance(node, (ast.Import, ast.ImportFrom)) and (
                            "ImageMath" in (getattr(node, "module", "") or "")
                            or any("ImageMath" in alias.name for alias in node.names)
                        )
                        attribute = isinstance(node, ast.Attribute) and node.attr == "ImageMath"
                        dynamic = isinstance(node, ast.Constant) and node.value == "PIL.ImageMath"
                        if imports or attribute or dynamic:
                            errors.append(f"Unsupported ImageMath usage in: {name}")
                            break
    workflow = yaml.load(
        (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader
    )
    if len(workflow.get("jobs", {})) != 1:
        errors.append("CI must contain exactly one job")
    for job in workflow.get("jobs", {}).values():
        for step in job.get("steps", []):
            if "uses" in step and not re.fullmatch(r"[^@]+@[0-9a-f]{40}", step["uses"]):
                errors.append("CI actions must be pinned to full commit SHAs")
    icons = ET.parse(ROOT / "static/icons.svg")
    identifiers = {node.attrib["id"] for node in icons.iter() if "id" in node.attrib}
    for template in (ROOT / "templates").glob("*.html"):
        text = template.read_text(encoding="utf-8")
        for icon in re.findall(r"icon\('([^']+)'", text):
            if icon not in identifiers:
                errors.append(f"Missing icon {icon} in {template.name}")
        for asset in re.findall(r"filename='([^']+)'", text):
            if not (ROOT / "static" / asset).is_file():
                errors.append(f"Missing asset {asset} in {template.name}")
    for asset in ("static/app.js", "static/style.css", "static/favicon.svg", "static/fonts/manrope.ttf"):
        if not (ROOT / asset).is_file():
            errors.append(f"Missing file: {asset}")
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print(
        json.dumps(
            {"tracked_files_checked": len(tracked), "ci_jobs": 1, "assets": "ok", "private_files": "excluded"}
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(check())
