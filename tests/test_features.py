"""Testes das melhorias: cada seção protege uma funcionalidade contra regressões."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


# ── Dependências ─────────────────────────────────────────────────────────────
def _requirements(path: Path):
    lines = [l.split("#")[0].strip() for l in path.read_text(encoding="utf-8").splitlines()]
    return [l for l in lines if l and not l.startswith("-r")]


def test_runtime_dependencies_are_pinned():
    """Uma versão nova de biblioteca não pode quebrar o Jarvis sem ninguém mudar nada."""
    for line in _requirements(ROOT / "core/requirements.txt"):
        assert re.fullmatch(r"[A-Za-z0-9_.\-\[\]]+==[\w.]+", line), f"versão não fixada: {line}"


def test_test_tools_stay_out_of_the_runtime():
    runtime = {l.split("==")[0].lower() for l in _requirements(ROOT / "core/requirements.txt")}
    assert "pytest" not in runtime
    dev = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "pytest==" in dev and "-r core/requirements.txt" in dev
    assert "-r requirements-dev.txt" in (ROOT / "requirements.txt").read_text(encoding="utf-8")


def test_start_script_reinstalls_when_requirements_change():
    """Antes, o start.bat só instalava se um import falhasse: dependências novas nunca chegavam."""
    script = (ROOT / "start.bat").read_text(encoding="utf-8")
    assert "fc /b core\\requirements.txt venv\\requirements.installed" in script
    assert "copy /y core\\requirements.txt venv\\requirements.installed" in script
