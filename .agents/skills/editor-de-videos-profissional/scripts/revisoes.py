#!/usr/bin/env python3
"""Localize um trecho, aplique uma revisão e restaure versões aprovadas."""

import argparse
import copy
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from editar import STYLES, build_edl, color, finish_picture, load_plan, number, publish_local
from historico import activate, first_state, get_version, locked_history, next_id, save_version, stamp
from legendas import normalized_tokens, write_ass, write_srt
from midia import EditError, read_json, run, verify, write_json
from tempo import (
    mapped_intervals, pieces_for, project_cues, project_intervals, project_timeline,
    project_transitions, project_words, render_pieces,
)


def optional_json(path: Path) -> dict:
    return read_json(path) if path.is_file() else {}


def archives(edit: Path) -> tuple[list[dict], list[dict]]:
    cues = optional_json(edit / "captions.json").get("cues", [])
    faces = optional_json(edit / "face_layout.json").get("segments", [])
    return cues, faces


def baseline(work: Path, history: dict, plan_path: Path | None) -> dict:
    if history["ativa"]:
        raise EditError("Já existe uma versão ativa. Use historico ou revisar.")
    result = read_json(work / "resultado.json")
    edit = Path(result["montagem"])
    if not (edit / "composicao.mp4").is_file() or not Path(result["mp4"]).is_file():
        raise EditError("A composição e o MP4 da entrega anterior precisam estar disponíveis.")
    sources = read_json(work / "analise.json")["fontes"]
    plan = load_plan(plan_path or work / "plano.json", sources)
    video = result["video"]
    geometry = (video["largura"], video["altura"], round(video["fps"]))
    if build_edl(plan, sources, *geometry) != read_json(edit / "edl.json"):
        raise EditError("O plano informado difere dos cortes da entrega. Use o plano daquela versão.")
    cues, faces = archives(edit)
    rendered = edit / "legendas.ass"
    if rendered.is_file():
        with tempfile.TemporaryDirectory(dir=work) as temporary:
            candidate = Path(temporary) / "legendas.ass"
            write_ass(candidate, cues if result["legendas_embutidas"] else [], plan,
                      *geometry[:2], video["duracao"], faces)
            if candidate.read_bytes() != rendered.read_bytes():
                raise EditError("O plano informado difere das legendas ou da animação entregue.")
    version = next_id(work, history)
    save_version(work, history, version, None, first_state(plan, result, STYLES[plan["estilo"]].dissolve),
                 result, "Entrega anterior registrada")
    return get_version(work, history)[2]


def seconds(value, maximum: float) -> float:
    if isinstance(value, str):
        parts = value.replace(",", ".").split(":")
        if not 1 <= len(parts) <= 3 or any(not re.fullmatch(r"\d+(?:\.\d+)?", part) for part in parts):
            raise EditError(f"Tempo inválido: {value}")
        value = sum(float(part) * 60 ** index for index, part in enumerate(reversed(parts)))
    return number(value, "tempo da montagem", 0, maximum)


def words_for(work: Path, edit: Path, timeline: dict, cues: list[dict]) -> list[list[dict]]:
    aligned = optional_json(edit / "transcripts/cut-alinhado.json").get("words", [])
    captioned = [word for cue in cues for word in cue["words"]]
    if aligned or captioned:
        return [aligned, captioned]
    original = {}
    for source in optional_json(work / "analise.json").get("fontes", []):
        if source.get("transcricao"):
            original[source["id"]] = optional_json(work / source["transcricao"]).get("words", [])
    words = []
    for row in timeline["segments"]:
        if row.get("source") in original:
            start = row["audio_src_start"]
            end = start + row["out_end"] - row["out_start"]
            words.extend(project_words(original[row["source"]], start, end, row["out_start"] - start))
    return [words]


def phrase_hits(text: str, alternatives: list[list[dict]]) -> list[dict]:
    query = normalized_tokens(text)
    if not query:
        raise EditError("Informe palavras da fala para localizar.")
    for words in alternatives:
        tokens = [(token, word) for word in words for token in normalized_tokens(word["text"])]
        matches = []
        for index in range(len(tokens) - len(query) + 1):
            group = tokens[index:index + len(query)]
            if [item[0] for item in group] == query:
                begin, end = group[0][1]["start"], group[-1][1]["end"]
                hit = {"inicio": begin, "fim": end}
                if not matches or matches[-1] != hit:
                    matches.append(hit)
        if matches:
            return matches
    return []


def locate(alvo: dict, words: list[list[dict]], duration: float) -> list[dict]:
    if not isinstance(alvo, dict):
        raise EditError("Use um alvo com frase, tempo ou inicio e fim.")
    if "frase" in alvo:
        if not isinstance(alvo["frase"], str):
            raise EditError("A frase precisa ser um texto.")
        hits = phrase_hits(alvo["frase"], words)
        if "ocorrencia" in alvo:
            index = alvo["ocorrencia"]
            if type(index) is not int or not 1 <= index <= len(hits):
                raise EditError(f"Escolha uma ocorrência de 1 a {len(hits)} da frase.")
            return [hits[index - 1]]
        return [{**hit, "ocorrencia": index} for index, hit in enumerate(hits, 1)]
    if "tempo" in alvo:
        mark = seconds(alvo["tempo"], duration)
        return [{"inicio": mark, "fim": mark}]
    begin = seconds(alvo.get("inicio"), duration)
    end = seconds(alvo.get("fim"), duration)
    if end <= begin:
        raise EditError("O final do intervalo deve vir depois do início.")
    return [{"inicio": begin, "fim": end}]


def unique(rows: list[dict], label: str) -> dict:
    if not rows:
        raise EditError(f"{label} ausente. Confira a frase ou o tempo da montagem.")
    if len(rows) > 1:
        marks = ", ".join(f"{row['inicio']:.3f}–{row['fim']:.3f} s" for row in rows)
        raise EditError(f"{label} aparece em {marks}. Indique a ocorrência ou o tempo.")
    return rows[0]


def overlaps(begin: float, end: float, where: dict) -> bool:
    left, right = where["inicio"], where["fim"]
    return begin <= left < end if left == right else left < end and begin < right


def subtitle_options(row: dict) -> dict:
    settings = {}
    if "tamanho" in row:
        settings["tamanho"] = number(row["tamanho"], "tamanho", .5, 1.5)
    for key in ("cor", "cor_ativa"):
        if key in row:
            settings[key] = color(row[key])
    if "fonte" in row:
        name = row["fonte"]
        if not isinstance(name, str) or not re.fullmatch(r"[\w .'-]{1,64}", name.strip()):
            raise EditError("Use o nome de uma fonte instalada.")
        family = run(["fc-match", "--format=%{family}", name]).stdout.split(",")
        if name.strip().casefold() not in {value.strip().casefold() for value in family}:
            raise EditError(f"Fonte indisponível: {name}")
        settings["fonte"] = name.strip()
    if "animacao" in row:
        if row["animacao"] not in ("dinamica", "suave", "fixa"):
            raise EditError("Use dinamica, suave ou fixa para a animação da legenda.")
        settings["animacao"] = row["animacao"]
    if not settings:
        raise EditError("Informe tamanho, cor, cor_ativa, fonte ou animacao na revisão de legenda.")
    return settings


def apply_changes(state: dict, request: dict, timeline: dict, cues: list[dict],
                  words: list[list[dict]]) -> list[dict]:
    changes = request.get("alteracoes")
    if not isinstance(changes, list) or not changes:
        raise EditError("Inclua uma lista alteracoes no pedido de revisão.")
    edits = []
    duration = timeline["duration"]
    fps = timeline["fps"]
    for row in changes:
        if not isinstance(row, dict):
            raise EditError("Cada alteração precisa de um tipo e do respectivo alvo.")
        kind = row.get("tipo")
        target = row.get("alvo")
        if target is None and kind == "legenda":
            where = {"inicio": 0, "fim": duration}
        else:
            search = list(reversed(words)) if kind == "legenda" and "frase" in (target or {}) else words
            where = unique(locate(target, search, duration), "Trecho")
        begin, end = where["inicio"], where["fim"]
        span = {"inicio": begin, "fim": end}
        if kind == "legenda":
            selected = [cue for cue in cues if overlaps(cue["start"], cue["end"], span)]
            if not selected:
                raise EditError("O trecho escolhido não contém legendas.")
            if begin == end:
                selected_cue = selected[0]
                span = {"inicio": selected_cue["start"], "fim": selected_cue["end"]}
            state["ajustes_legenda"].append({**span, "visual": subtitle_options(row)})
        elif kind == "animacao":
            layer = row.get("camada", "titulo")
            effect = row.get("efeito")
            if layer == "titulo":
                titles = [title for title in state["edicao"]["titulos"]
                          if overlaps(title["inicio"], title["fim"], span)]
                title = unique(titles, "Título")
                if effect not in ("deslizar", "fundir", "pulso", "fixa"):
                    raise EditError("Use deslizar, fundir, pulso ou fixa no título.")
                title["animacao"] = effect
            elif layer == "transicao":
                options = [item for item in state["transicoes"]
                           if begin - .35 <= item["tempo"] <= end + .35]
                match = unique([{**item, "inicio": item["tempo"], "fim": item["tempo"]}
                                for item in options], "Transição")
                transition = next(item for item in options if item["tempo"] == match["tempo"])
                if effect not in ("dissolver", "corte"):
                    raise EditError("Use dissolver ou corte na transição.")
                transition["efeito"] = effect
                if "duracao" in row:
                    transition["duracao"] = number(row["duracao"], "duração da transição", 1 / fps, duration)
            else:
                raise EditError("Use titulo ou transicao como camada da animação.")
        elif kind == "zoom":
            if row.get("efeito", "remover") != "remover":
                raise EditError("Use remover como efeito da revisão de zoom.")
            if "inicio" not in target:
                shots = [{"inicio": shot["out_start"], "fim": shot["out_end"]}
                         for shot in timeline["segments"]
                         if overlaps(shot["out_start"], shot["out_end"], span)]
                span = unique(shots, "Plano com zoom")
            state["sem_zoom"].append(span)
        elif kind == "corte":
            if end <= begin:
                raise EditError("Informe o intervalo a retirar da montagem.")
            edits.append({**span, "tipo": kind})
        elif kind == "pausa":
            count = number(row.get("segundos"), "aumento da pausa", 1 / fps, 86400)
            edits.append({"tipo": kind, "inicio": end, "fim": end, "segundos": count})
        else:
            raise EditError("Use legenda, animacao, zoom, corte ou pausa na revisão.")
    state["alteracoes"].append(changes)
    return edits


def archive_link(source: Path | str, destination: Path | str) -> str:
    try:
        os.link(source, destination)
    except OSError:
        shutil.copy2(source, destination)
    return str(destination)


def copy_inputs(previous: Path, edit: Path) -> None:
    for filename in ("edl.json", "edit_data.json", "cut_timeline.json", "captions.json",
                     "face_layout.json", "waveform_words.json"):
        source = previous / filename
        if source.is_file():
            archive_link(source, edit / filename)
    for directory in ("transcripts", "verify"):
        source = previous / directory
        if source.is_dir():
            shutil.copytree(source, edit / directory, copy_function=archive_link)


def retime(edit: Path, previous: Path, state: dict, edits: list[dict], timeline: dict,
           cues: list[dict], faces: list[dict], keep_audio: bool) -> tuple[dict, list[dict], list[dict]]:
    print("Ajustando o tempo e conservando os demais trechos da composição.", flush=True)
    fps = timeline["fps"]
    pieces = pieces_for(edits, fps, timeline["frames"])
    render_pieces(previous / "composicao.mp4", edit / "composicao.mp4", pieces, fps, keep_audio)
    render_pieces(previous / "cut.mp4", edit / "cut.mp4", pieces, fps, keep_audio)
    state["edicao"]["titulos"] = project_intervals(state["edicao"]["titulos"], pieces, fps)
    for name in ("ajustes_legenda", "sem_zoom"):
        state[name] = project_intervals(state[name], pieces, fps)
    state["transicoes"] = project_transitions(state["transicoes"], pieces, fps)
    timeline = project_timeline(timeline, pieces)
    write_json(edit / "cut_timeline.json", timeline)
    cues = project_cues(cues, pieces, fps)
    subtitle_data = optional_json(edit / "captions.json")
    subtitle_data.pop("timeline_key", None)
    write_json(edit / "captions.json", {**subtitle_data, "cues": cues, "duration": timeline["duration"],
                                      "cut_boundaries": [row["out_start"] for row in timeline["segments"][1:]]})
    faces = project_intervals(faces, pieces, fps, "start", "end")
    write_json(edit / "face_layout.json", {**optional_json(edit / "face_layout.json"), "segments": faces,
                                         "duration": timeline["duration"]})
    for name in ("cut.json", "cut-alinhado.json"):
        path = edit / "transcripts" / name
        stored = optional_json(path)
        if stored:
            words = [word for begin, end, shift in mapped_intervals(0, float("inf"), pieces, fps)
                     for word in project_words(stored["words"], begin, end, shift)]
            write_json(path, {**stored, "words": words, "duration": timeline["duration"],
                              "text": " ".join(word["text"] for word in words)})
    waveform = edit / "waveform_words.json"
    marks = optional_json(waveform)
    if marks:
        shifted = []
        for begin, end, offset in mapped_intervals(0, float("inf"), pieces, fps):
            for word in project_words(marks["words"], begin, end, offset):
                whisper = round(max(0, word["whisper"] + offset), 6)
                shifted.append({**word, "i": len(shifted), "whisper": whisper,
                                "dif": round(word["start"] - whisper, 6)})
        write_json(waveform, {**marks, "video": str(edit / "composicao.mp4"),
                              "transcript": str(edit / "transcripts/cut.json"), "words": shifted})
    return timeline, cues, faces


def revise(work: Path, history: dict, request: dict, destination: Path | None) -> dict:
    record, original_state, previous_result = get_version(work, history)
    if request.get("base", record["id"]) != record["id"]:
        raise EditError(f"A versão ativa é {record['id']}. Confira a referência usada no pedido.")
    note = request.get("resumo", "Revisão solicitada")
    if not isinstance(note, str) or not note.strip():
        raise EditError("Inclua um resumo textual da revisão.")
    state = copy.deepcopy(original_state)
    previous = Path(previous_result["montagem"])
    timeline = read_json(previous / "cut_timeline.json")
    cues, faces = archives(previous)
    edits = apply_changes(state, request, timeline, cues, words_for(work, previous, timeline, cues))
    if state["ajustes_legenda"] != original_state["ajustes_legenda"] and not previous_result["legendas_embutidas"]:
        raise EditError("Esta entrega tem apenas legenda separada. O formato SRT guarda texto e tempos.")
    version = next_id(work, history)
    output = destination or (work / "entregas" / f"video-{version}.mp4")
    srt_output = output.with_suffix(".srt")
    if output.suffix.lower() != ".mp4" or output.exists() or output.is_symlink():
        raise EditError("Use um novo caminho de saída com extensão .mp4.")
    if previous_result["srt"] and (srt_output.exists() or srt_output.is_symlink()):
        raise EditError("Já existe um SRT com esse nome.")

    edit = Path(tempfile.mkdtemp(prefix=f"montagem-{version}-", dir=work))
    copy_inputs(previous, edit)
    keep_audio = previous_result["video"]["audio"]
    if edits:
        timeline, cues, faces = retime(edit, previous, state, edits, timeline, cues, faces, keep_audio)
    else:
        for name in ("cut.mp4", "composicao.mp4"):
            archive_link(previous / name, edit / name)

    width, height, fps, duration = (timeline[name] for name in ("width", "height", "fps", "duration"))
    plan = {**state["edicao"], "ajustes_legenda": state["ajustes_legenda"]}
    burned = cues if previous_result["legendas_embutidas"] else []
    text_visible = bool(burned or plan["titulos"])
    if text_visible:
        write_ass(edit / "legendas.ass", burned, plan, width, height, duration, faces)
    audio_override = edit / "cut.mp4" if keep_audio and optional_json(edit / "edit_data.json").get("base") else None
    final = edit / "final.mp4"
    print(f"Exportando {version} a partir de {record['id']}.", flush=True)
    finish_picture(edit, edit / "composicao.mp4", final, state["transicoes"], 0, fps, text_visible,
                   keep_audio, audio_override, edit / "cut.mp4", state["sem_zoom"])
    facts = verify(final, width, height, fps, duration, keep_audio)
    if abs(facts["duracao"] - duration) > .5 / fps:
        raise EditError("O MP4 revisado diverge da contagem de quadros do plano.")

    files = [(final, output)]
    srt = edit / "final.srt"
    if previous_result["srt"]:
        if edits:
            write_srt(srt, cues, duration)
        else:
            archive_link(previous / "final.srt", srt)
        if srt.is_file():
            files.append((srt, srt_output))
    publish_local(files)
    result = {**previous_result, "mp4": str(output), "srt": str(srt_output) if srt.is_file() else None,
              "video": facts, "montagem": str(edit), "trechos": len(timeline["segments"]),
              "transicoes": [row["tempo"] for row in state["transicoes"] if row["efeito"] == "dissolver"],
              "legendas_embutidas": bool(burned), "titulos": len(plan["titulos"]),
              "reuso": {"composicao": not edits, "transcricao": True, "tempos": not edits}}
    if edits:
        result["audio"] = None
    save_version(work, history, version, record["id"], state, result, note)
    return get_version(work, history)[2]


def restore(work: Path, history: dict, requested: str | None) -> dict:
    current, _, _ = get_version(work, history)
    version = requested or current["pai"]
    if not version:
        raise EditError("A primeira versão ainda está ativa.")
    target, _, result = get_version(work, history, version)
    if not Path(result["mp4"]).is_file():
        raise EditError("O arquivo da versão solicitada está ausente.")
    history["restauracoes"].append({"de": current["id"], "para": target["id"], "data": stamp()})
    activate(work, history, target["id"], result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    for name in ("registrar", "historico", "localizar", "revisar", "voltar"):
        command = subcommands.add_parser(name)
        command.add_argument("--trabalho", type=Path, required=True)
        if name == "registrar":
            command.add_argument("--plano", type=Path)
        if name == "localizar":
            selector = command.add_mutually_exclusive_group(required=True)
            selector.add_argument("--frase")
            selector.add_argument("--tempo")
        if name == "revisar":
            command.add_argument("--pedido", type=Path, required=True)
            command.add_argument("--saida", type=Path)
        if name == "voltar":
            command.add_argument("--versao")
    args = parser.parse_args()
    work = args.trabalho.expanduser().resolve()
    try:
        with locked_history(work) as history:
            if args.command == "registrar":
                result = baseline(work, history, args.plano)
            elif args.command == "historico":
                result = history
            elif args.command == "voltar":
                result = restore(work, history, args.versao)
            elif args.command == "revisar":
                destination = args.saida.expanduser().absolute() if args.saida else None
                result = revise(work, history, read_json(args.pedido), destination)
            else:
                version, state, project = get_version(work, history)
                edit = Path(project["montagem"])
                timeline = read_json(edit / "cut_timeline.json")
                cues, _ = archives(edit)
                selector = {"frase": args.frase} if args.frase is not None else {"tempo": args.tempo}
                hits = locate(selector, words_for(work, edit, timeline, cues), timeline["duration"])
                result = {"versao": version["id"], "trechos": [
                    {**hit,
                     "cortes": [row["id"] for row in timeline["segments"]
                                if overlaps(row["out_start"], row["out_end"], hit)],
                     "titulos": [title["texto"] for title in state["edicao"]["titulos"]
                                 if overlaps(title["inicio"], title["fim"], hit)]}
                    for hit in hits]}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (EditError, ValueError, OSError, KeyError, TypeError) as error:
        print(f"Erro: {error}", file=sys.stderr)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
