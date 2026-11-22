#!/usr/bin/env python3
"""Analise, monte e exporte vídeos MP4 ou MOV com o Editonny local."""

import argparse
import math
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from historico import register_render
from legendas import normalized_tokens, write_ass, write_srt
from midia import (
    EditError, FORMATS, RATES, Tools, inspect_file, measurable_loudness,
    read_json, run, signature, verify, write_json,
)


@dataclass(frozen=True)
class Style:
    pause: float
    padding: float
    caption_style: str
    caption_words: int
    active_color: str
    push_in: float
    dissolve: float


STYLES = {
    "reels": Style(.40, .07, "impact", 3, "#79E9D8", .045, .19),
    "comercial": Style(.56, .13, "pulse", 4, "#ABE5FF", .035, .23),
    "cinematografico": Style(.82, .17, "pulse", 6, "#E9D6A9", .021, .30),
}
SUBTITLE_MODES = ("ambas", "embutidas", "srt", "nenhuma")
NOISE_MODES = {"nenhuma": "off", "leve": "light", "forte": "strong"}
VIDEO_SUFFIXES = (".mp4", ".mov")


def choose_style(requested: str, sources: list[dict]) -> str:
    if requested in STYLES:
        return requested
    if requested != "auto":
        raise EditError("Use reels, comercial, cinematografico ou auto em estilo.")
    first = sources[0]
    short_vertical = first["largura"] < first["altura"] and sum(s["duracao"] for s in sources) <= 95
    return "reels" if short_vertical else "cinematografico"


def base_plan(style_name: str, aspect: str, sources: list[dict]) -> dict:
    style = choose_style(style_name, sources)
    return {
        "estilo": style, "formato": aspect, "remover_pausas": True, "legendas": "ambas",
        "cor_legenda": STYLES[style].active_color, "destaques": {}, "correcoes": {},
        "cor": "natural", "luz": 0, "reducao_ruido": "auto", "zooms": True, "transicoes": True,
        "titulos": [],
        "trechos": [{"fonte": source["id"], "inicio": 0, "fim": round(source["duracao"], 6)}
                    for source in sources],
    }


def analyse(inputs: list[Path], work: Path, style: str, aspect: str) -> None:
    paths = [path.expanduser().resolve() for path in inputs]
    for path in paths:
        if not path.is_file() or path.suffix.lower() not in VIDEO_SUFFIXES:
            raise EditError(f"Informe um MP4 ou MOV local e legível: {path}")
    if (work / "analise.json").exists() or (work / "plano.json").exists():
        raise EditError("Essa pasta já tem análise ou plano. Reuse-a com renderizar ou indique outra pasta.")
    work.mkdir(parents=True, exist_ok=True)
    tools = Tools()
    sources = []
    for index, path in enumerate(paths, 1):
        print(f"Analisando fonte v{index}: {path.name}", flush=True)
        sources.append(inspect_file(tools, path, work, f"v{index}"))
    write_json(work / "analise.json", {"fontes": sources})
    write_json(work / "plano.json", base_plan(style, aspect, sources))
    print(f"Análise e plano salvos em {work}", flush=True)


def number(value, label: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EditError(f"{label} precisa ser numérico.")
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise EditError(f"{label} precisa estar entre {minimum:g} e {maximum:g}.")
    return float(value)


def flag(mapping: dict, key: str, default: bool) -> bool:
    value = mapping.get(key, default)
    if not isinstance(value, bool):
        raise EditError(f"{key} precisa ser true ou false.")
    return value


def color(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"#[\da-fA-F]{6}", value, flags=re.ASCII):
        raise EditError("Informe as cores em #RRGGBB.")
    return value.upper()


def string_map(plan: dict, label: str) -> dict[str, str]:
    mapping = plan[label]
    if not isinstance(mapping, dict) or any(
        not isinstance(value, str) or not value.strip() or not normalized_tokens(key)
        for key, value in mapping.items()
    ):
        raise EditError(f"{label} deve associar termos a textos não vazios.")
    return mapping


def load_plan(path: Path, sources: list[dict]) -> dict:
    supplied = read_json(path)
    plan = base_plan(supplied.get("estilo", "auto"), supplied.get("formato", "original"), sources)
    style = plan["estilo"]
    unsupported = set(supplied) - (set(plan) | {"fps", "resolucao"})
    if unsupported:
        raise EditError(f"Campos desconhecidos no plano: {', '.join(sorted(unsupported))}.")
    plan.update(supplied)
    plan["estilo"] = style
    for field in ("remover_pausas", "zooms", "transicoes"):
        plan[field] = flag(plan, field, True)
    if plan["legendas"] not in SUBTITLE_MODES or plan["cor"] not in ("natural", "original"):
        raise EditError("Confira os valores de legendas e cor nas instruções do plano.")
    if plan["reducao_ruido"] not in ("auto", *NOISE_MODES):
        raise EditError("Use auto, leve, forte ou nenhuma em reducao_ruido.")
    plan["luz"] = number(plan["luz"], "luz", -.05, .05)
    plan["cor_legenda"] = color(plan["cor_legenda"])
    plan["destaques"] = {term: color(value) for term, value in string_map(plan, "destaques").items()}
    plan["correcoes"] = string_map(plan, "correcoes")
    if not isinstance(plan["titulos"], list):
        raise EditError("titulos deve ser uma lista.")
    for title in plan["titulos"]:
        if not isinstance(title, dict) or not isinstance(title.get("texto"), str) or not title["texto"].strip():
            raise EditError("Cada título exige texto, inicio e fim em segundos.")
        begin = number(title.get("inicio"), "inicio do título", 0, 86400)
        end = number(title.get("fim"), "fim do título", 0, 86400)
        if "altura" in title:
            number(title["altura"], "altura do título", .13, .80)
        if title.get("animacao", "deslizar") not in ("deslizar", "fundir", "pulso", "fixa"):
            raise EditError("Use deslizar, fundir, pulso ou fixa na animação do título.")
        if end - begin < .16:
            raise EditError("Cada título precisa durar pelo menos 0,16 s.")
    return plan


def output_geometry(plan: dict, source: dict) -> tuple[int, int, int]:
    aspect = plan["formato"]
    if not isinstance(aspect, str) or aspect not in ("original", *FORMATS):
        raise EditError("Use formato original, 9:16, 16:9, 4:5 ou 1:1.")
    original = tuple(max(16, dimension - dimension % 2) for dimension in (source["largura"], source["altura"]))
    width, height = FORMATS.get(aspect, original)
    if "resolucao" in plan:
        size = plan["resolucao"]
        if not isinstance(size, list) or len(size) != 2 or any(
            type(dimension) is not int or dimension % 2 or not 16 <= dimension <= 8192 for dimension in size
        ):
            raise EditError("resolucao exige dois números inteiros pares entre 16 e 8192.")
        width, height = size
        if aspect != "original" and abs(width / height - FORMATS[aspect][0] / FORMATS[aspect][1]) > .004:
            raise EditError("A resolução não corresponde à proporção solicitada.")
    fps = plan.get("fps", min(RATES, key=lambda rate: abs(rate - (source["fps"] or 30))))
    if type(fps) is not int or fps not in RATES:
        raise EditError("Use fps 24, 25, 30, 48, 50 ou 60.")
    return width, height, fps


def retained_ranges(begin: float, end: float, source: dict, style: Style) -> list[tuple]:
    if not source["palavras"]:
        return [(begin, end)]
    kept = []
    cursor = begin
    for start, stop in source["pausas"]:
        left, right = max(begin, start), min(end, stop)
        if right - left < style.pause:
            continue
        remove_from = left if left == begin else left + style.padding
        remove_to = right if right == end else right - style.padding
        if remove_from > cursor:
            kept.append((cursor, remove_from))
        cursor = max(cursor, remove_to)
    if cursor < end:
        kept.append((cursor, end))
    return kept or [(begin, end)]


def build_edl(plan: dict, sources: list[dict], width: int, height: int, fps: int) -> dict:
    by_id = {source["id"]: source for source in sources}
    selections = plan["trechos"]
    if not isinstance(selections, list) or not selections:
        raise EditError("trechos precisa indicar ao menos um intervalo a manter.")
    style = STYLES[plan["estilo"]]
    ranges = []
    for selection in selections:
        key = selection.get("fonte") if isinstance(selection, dict) else None
        if not isinstance(key, str) or key not in by_id:
            raise EditError("Um trecho referencia uma fonte ausente da análise.")
        source = by_id[key]
        begin = number(selection.get("inicio"), "inicio do trecho", 0, source["duracao"] + 1e-6)
        end = min(source["duracao"], number(selection.get("fim"), "fim do trecho", 0, source["duracao"] + 1e-6))
        if end - begin < 1.0 / fps:
            raise EditError(f"O trecho {key} em {begin:g} s precisa durar ao menos um quadro.")
        portions = [(begin, end)]
        if plan["remover_pausas"] and not flag(selection, "preservar_pausas", False):
            portions = retained_ranges(begin, end, source, style)
        options = {}
        for name in ("x", "y"):
            field = f"foco_{name}"
            if field in selection:
                options[f"focus_{name}"] = number(selection[field], field, 0, 1)
        if "ganho_db" in selection:
            options["gain_db"] = number(selection["ganho_db"], "ganho_db", -18, 12)
        for start, stop in portions:
            if stop - start >= 1.0 / fps:
                ranges.append({"id": f"r{len(ranges) + 1:04}", "source": key, "start": start, "end": stop,
                               "dry": False, **options})
    if not ranges:
        raise EditError("A seleção deixou a montagem sem quadros.")
    grade = "none"
    if plan["cor"] == "natural":
        grade = f"eq=contrast=1.025:saturation=1.025:brightness={plan['luz']:.4f}"
    elif plan["luz"]:
        grade = f"eq=brightness={plan['luz']:.4f}"
    keys = {row["source"] for row in ranges}
    return {"sources": {key: by_id[key]["arquivo"] for key in by_id if key in keys},
            "ranges": ranges, "grade": grade, "output": {"width": width, "height": height, "fps": fps}}


def captions_for_cut(tools: Tools, edit: Path, sound: Path, plan: dict,
                     sources: list[dict], duration: float) -> list[dict]:
    if plan["legendas"] == "nenhuma" or not any(source["palavras"] for source in sources):
        return []
    transcript = edit / "transcripts/cut.json"
    data = tools.transcribe(sound, transcript)
    if not data:
        return []
    word_marks = edit / "waveform_words.json"
    tools.helper("align_words.py", "--video", sound, "--transcript", transcript, "-o", word_marks)
    aligned = read_json(word_marks)["words"]
    words = data["words"]
    for word, mark in zip(words, aligned, strict=True):
        word["start"] = min(duration, max(0.0, mark["start"]))
        word["end"] = min(duration, max(word["start"], word["end"]))
    adjusted = edit / "transcripts/cut-alinhado.json"
    write_json(adjusted, data)
    style = STYLES[plan["estilo"]]
    corrections = [f"--replace={wrong}={right}" for wrong, right in plan["correcoes"].items()]
    tools.helper("captions.py", "--edit-dir", edit, "--from", "cut", "--transcript", adjusted,
                 "--style", style.caption_style, "--max-words", style.caption_words, "--screen", "no", *corrections)
    return read_json(edit / "captions.json")["cues"]


def transition_points(timeline: dict, sources: list[dict], style: Style) -> list[float]:
    scenes = {source["id"]: source["mudancas_de_cena"] for source in sources}
    marks = []
    segments = timeline["segments"]
    for previous, following in zip(segments, segments[1:]):
        if min(row["out_end"] - row["out_start"] for row in (previous, following)) < .65:
            continue
        jump = following["src_start"] - previous["src_end"]
        scene_changed = any(previous["src_end"] <= point <= following["src_start"]
                            for point in scenes.get(previous["source"], []))
        if previous["source"] != following["source"] or scene_changed or abs(jump) >= 1.35:
            mark = following["out_start"]
            if not marks or mark - marks[-1] >= max(1.4, style.dissolve * 4):
                marks.append(mark)
    if len(marks) > 8:
        return [marks[round(index * (len(marks) - 1) / 7)] for index in range(8)]
    return marks


def finish_picture(edit: Path, composed: Path, final: Path, transitions: list, dissolve: float,
                   fps: int, use_subtitles: bool, keep_audio: bool, audio_override: Path | None,
                   zoom_source: Path | None = None, no_zoom: list[dict] | None = None) -> None:
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-filter_complex_threads", "1",
            "-i", composed]
    filters = []
    label = "0:v"
    input_index = 1
    spans = no_zoom or []
    if spans:
        condition = "+".join(f"gte(t,{row['inicio']:.6f})*lt(t,{row['fim']:.6f})" for row in spans)
        args += ["-i", zoom_source]
        filters.append(f"[{label}][{input_index}:v]overlay=eof_action=pass:repeatlast=0:"
                       f"enable='{condition}'[semzoom]")
        label = "semzoom"
        input_index += 1
    for i, transition in enumerate(transitions):
        if isinstance(transition, dict):
            if transition["efeito"] == "corte":
                continue
            moment, fade_length = transition["tempo"], transition["duracao"]
        else:
            moment, fade_length = transition, dissolve
        picture = edit / f"transicao-{i}.png"
        time = max(0, (round(moment * fps) - 1) / fps)
        source = zoom_source if any(row["inicio"] <= time < row["fim"] for row in spans) else composed
        run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{time:.6f}", "-i", source,
             "-frames:v", 1, "-update", "1", picture])
        args += ["-framerate", str(fps), "-loop", "1", "-t", f"{fade_length + 1 / fps:.6f}", "-i", picture]
        filters.append(f"[{input_index}:v]format=yuva420p,fade=t=out:st=0:d={fade_length:.4f}:alpha=1,"
                       f"setpts=PTS-STARTPTS+{moment:.6f}/TB[imagem{i}]")
        filters.append(f"[{label}][imagem{i}]overlay=eof_action=pass:repeatlast=0:"
                       f"enable='gte(t,{moment:.6f})'[dissolve{i}]")
        label = f"dissolve{i}"
        input_index += 1
    if audio_override:
        args += ["-i", audio_override]
    if use_subtitles:
        filters.append(f"[{label}]ass=legendas.ass[texto]")
        label = "texto"
    if filters:
        args += ["-filter_complex", ";".join(filters), "-map", f"[{label}]", "-c:v", "libx264",
                 "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p", "-threads", "2",
                 "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
    else:
        args += ["-map", "0:v:0", "-c:v", "copy"]
    if keep_audio:
        audio_track = f"{input_index}:a:0" if audio_override else "0:a:0"
        args += ["-map", audio_track, "-c:a", "copy"]
    args += ["-map_metadata", "-1", "-movflags", "+faststart", final]
    run(args, cwd=edit)


def publish_local(artifacts: list[tuple[Path, Path]]) -> None:
    # Stage beside the requested output so that linking is atomic and cannot overwrite old versions.
    staged = []
    committed = []
    try:
        for source, destination in artifacts:
            destination.parent.mkdir(parents=True, exist_ok=True)
            descriptor, name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
            os.close(descriptor)
            temporary = Path(name)
            staged.append((temporary, destination))
            shutil.copyfile(source, temporary)
        for temporary, destination in staged:
            os.link(temporary, destination)
            committed.append((temporary, destination))
    except OSError:
        for temporary, destination in committed:
            if destination.exists() and destination.samefile(temporary):
                destination.unlink()
        raise
    finally:
        for temporary, _ in staged:
            temporary.unlink(missing_ok=True)


def render(work: Path, path: Path | None, output: Path) -> None:
    if output.suffix.lower() != ".mp4" or output.exists() or output.is_symlink():
        raise EditError("Use um novo caminho de saída com extensão .mp4.")
    sources = read_json(work / "analise.json")["fontes"]
    for source in sources:
        original = Path(source["arquivo"])
        if not original.is_file() or signature(original) != source["assinatura"]:
            raise EditError(f"A fonte mudou após a análise. Refaça a análise de {original.name}.")
    plan = load_plan(path or (work / "plano.json"), sources)
    srt_destination = output.with_suffix(".srt")
    if plan["legendas"] in ("ambas", "srt") and (srt_destination.exists() or srt_destination.is_symlink()):
        raise EditError("Já existe um SRT com esse nome. Escolha outro nome para o MP4.")
    selections = plan["trechos"]
    first = selections[0] if isinstance(selections, list) and selections else None
    first_id = first.get("fonte") if isinstance(first, dict) else None
    first_source = next((source for source in sources if source["id"] == first_id), None)
    if first_source is None:
        raise EditError("Informe o primeiro trecho com uma fonte presente na análise.")
    width, height, fps = output_geometry(plan, first_source)
    edl = build_edl(plan, sources, width, height, fps)
    used = [source for source in sources if source["id"] in edl["sources"]]
    tools = Tools(speech=any(source["palavras"] for source in used))
    edit = Path(tempfile.mkdtemp(prefix="montagem-", dir=work))
    write_json(edit / "edl.json", edl)

    print("Cortando as fontes e preparando a faixa de áudio.", flush=True)
    tools.helper("render_cut.py", edit / "edl.json", "--jobs", "1", "--no-jcut")
    timeline = read_json(edit / "cut_timeline.json")
    duration = timeline["duration"]
    if any(title["inicio"] >= duration for title in plan["titulos"]):
        raise EditError(f"Há um título que começa depois do fim da montagem ({duration:.2f} s).")

    style = STYLES[plan["estilo"]]
    requested_noise = plan["reducao_ruido"]
    if requested_noise == "auto":
        measured = [source["ruido"].get("suggest") for source in used
                    if source["palavras"] and source["ruido"].get("noise_from") == "pauses"]
        noise = "light" if any(mode in ("light", "strong") for mode in measured) else "off"
    else:
        noise = NOISE_MODES[requested_noise]
    zooms = plan["zooms"] and duration >= 1.5
    composition = {
        "camera": {"zoom_cuts": zooms and plan["estilo"] == "reels",
                   "zoom_levels": [1.0, 1.045], "push_in": zooms, "push_in_amount": style.push_in},
        "audio": {"denoise": noise},
        "loudness": {"i": -14, "tp": -1.6, "lra": 11},
    }
    cut = edit / "cut.mp4"
    keep_audio = any(source["audio"] for source in used)
    audio_override = None
    if not keep_audio or not measurable_loudness(cut):
        video_only = edit / "composicao-base.mp4"
        run(["ffmpeg", "-v", "error", "-nostdin", "-i", cut, "-map", "0:v:0", "-c:v", "copy", video_only])
        composition["base"] = video_only.name
        composition["audio"]["denoise"] = "off"
        if keep_audio:
            audio_override = cut
    write_json(edit / "edit_data.json", composition)
    composed = edit / "composicao.mp4"
    print("Compondo o vídeo e normalizando o áudio.", flush=True)
    tools.helper("compose_final.py", edit / "edit_data.json", "-o", composed)

    print("Transcrevendo e alinhando as palavras do áudio editado.", flush=True)
    cues = captions_for_cut(tools, edit, audio_override or composed, plan, used, duration)
    burned_cues = cues if plan["legendas"] in ("ambas", "embutidas") else []
    use_subtitles = bool(burned_cues or plan["titulos"])
    if use_subtitles:
        face_file = edit / "face_layout.json"
        faces = read_json(face_file).get("segments", []) if face_file.is_file() else []
        write_ass(edit / "legendas.ass", burned_cues, plan, width, height, duration, faces)
    transitions = transition_points(timeline, sources, style) if plan["transicoes"] else []
    final = edit / "final.mp4"
    print("Exportando e decodificando o MP4 para conferência.", flush=True)
    finish_picture(edit, composed, final, transitions, style.dissolve, fps, use_subtitles, keep_audio, audio_override)
    facts = verify(final, width, height, fps, duration, keep_audio)
    render_report = read_json(edit / "verify/final_report.json")

    artifacts = [(final, output)]
    srt = edit / "final.srt"
    if cues and plan["legendas"] in ("ambas", "srt"):
        write_srt(srt, cues, facts["duracao"])
        if srt.is_file():
            artifacts.append((srt, srt_destination))
    publish_local(artifacts)
    result = {
        "mp4": str(output), "srt": str(srt_destination) if srt.is_file() else None,
        "estilo": plan["estilo"], "video": facts, "transicoes": transitions,
        "legendas_embutidas": bool(burned_cues), "titulos": len(plan["titulos"]),
        "trechos": len(timeline["segments"]), "montagem": str(edit),
        "audio": render_report.get("loudness"), "reducao_ruido": render_report.get("denoise"),
        "avisos": render_report.get("warnings", []),
    }
    write_json(edit / "resultado.json", result)
    register_render(work, plan, result, style.dissolve)
    for _, destination in artifacts:
        print(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    for name in ("analisar", "editar"):
        command = subcommands.add_parser(name, help="analisa fontes e gera um plano" if name == "analisar"
                                         else "analisa e exporta usando o plano padrão")
        command.add_argument("videos", nargs="+", type=Path)
        command.add_argument("--trabalho", required=True, type=Path)
        command.add_argument("--estilo", choices=("auto", *STYLES), default="auto")
        command.add_argument("--formato", choices=("original", *FORMATS), default="original")
        if name == "editar":
            command.add_argument("--saida", type=Path)
    command = subcommands.add_parser("renderizar", help="executa cortes e exporta o MP4 e o SRT")
    command.add_argument("--trabalho", required=True, type=Path)
    command.add_argument("--plano", type=Path)
    command.add_argument("--saida", type=Path)
    options = parser.parse_args()
    work = options.trabalho.expanduser().resolve()
    try:
        if options.command in ("analisar", "editar"):
            analyse(options.videos, work, options.estilo, options.formato)
        if options.command in ("renderizar", "editar"):
            output = options.saida.expanduser().absolute() if options.saida else work / "final.mp4"
            render(work, getattr(options, "plano", None), output)
    except (EditError, OSError, ValueError, KeyError, TypeError) as error:
        print(f"Erro: {error}", file=sys.stderr)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
