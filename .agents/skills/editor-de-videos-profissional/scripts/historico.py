"""Record approved render settings and keep a pointer to the active version."""

import fcntl
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from midia import EditError, read_json, write_json


@contextmanager
def locked_history(work: Path):
    if not work.is_dir():
        raise EditError(f"Pasta de edição ausente: {work}")
    with (work / ".historico.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = work / "historico.json"
        yield read_json(path) if path.is_file() else {"ativa": None, "versoes": [], "restauracoes": []}


def version_dir(work: Path, version: str) -> Path:
    if not re.fullmatch(r"v\d{3,}", version or ""):
        raise EditError("Informe uma versão como v001.")
    return work / "versoes" / version


def next_id(work: Path, history: dict) -> str:
    index = 1 + max((int(row["id"][1:]) for row in history["versoes"]), default=0)
    while version_dir(work, f"v{index:03d}").exists():
        index += 1
    return f"v{index:03d}"


def get_version(work: Path, history: dict, version: str | None = None) -> tuple[dict, dict, dict]:
    version = version or history["ativa"]
    record = next((row for row in history["versoes"] if row["id"] == version), None)
    if record is None:
        raise EditError("Versão ausente. Para uma entrega antiga, rode o comando registrar.")
    folder = version_dir(work, version)
    result = read_json(folder / "resultado.json")
    old_edit = Path(result["montagem"])
    local_edit = work / old_edit.name
    if local_edit.is_dir():
        result["montagem"] = str(local_edit)
        for key, name in (("mp4", "final.mp4"), ("srt", "final.srt")):
            cached = local_edit / name
            if result[key] and cached.is_file() and (local_edit != old_edit or not Path(result[key]).is_file()):
                result[key] = str(cached)
    result["plano"] = str(folder / "plano.json")
    return record, read_json(folder / "plano.json"), result


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def activate(work: Path, history: dict, version: str, result: dict) -> None:
    history["ativa"] = version
    write_json(work / "historico.json", history)
    write_json(work / "resultado.json", result)


def save_version(work: Path, history: dict, version: str, parent: str | None,
                 state: dict, result: dict, note: str) -> None:
    folder = version_dir(work, version)
    folder.mkdir(parents=True, exist_ok=False)
    record = {"id": version, "pai": parent, "resumo": note, "data": stamp()}
    result = {**result, "versao": version, "versao_base": parent,
              "plano": str(folder / "plano.json"), "resumo": note}
    write_json(folder / "plano.json", state)
    write_json(folder / "resultado.json", result)
    history["versoes"].append(record)
    activate(work, history, version, result)


def first_state(plan: dict, result: dict, dissolve: float) -> dict:
    return {
        "edicao": plan,
        "ajustes_legenda": [],
        "sem_zoom": [],
        "transicoes": [{"tempo": time, "efeito": "dissolver", "duracao": dissolve}
                       for time in result["transicoes"]],
        "alteracoes": [],
    }


def register_render(work: Path, plan: dict, result: dict, dissolve: float) -> None:
    with locked_history(work) as history:
        parent = history["ativa"]
        version = next_id(work, history)
        note = "Primeira entrega" if parent is None else "Montagem renderizada a partir do plano"
        save_version(work, history, version, parent, first_state(plan, result, dissolve), result, note)
