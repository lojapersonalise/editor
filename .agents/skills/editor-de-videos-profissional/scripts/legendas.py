"""Export subtitle cues and render word highlighting with FFmpeg/libass."""

import re
import unicodedata
from pathlib import Path


def normalized_tokens(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKD", text.casefold())
    return re.findall(r"\w+", "".join(char for char in folded if not unicodedata.combining(char)))


def cue_text(cue: dict) -> str:
    return " ".join(" ".join(word["text"].split()) for word in cue["words"]).strip()


def srt_time(milliseconds: int) -> str:
    seconds, milliseconds = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"


def write_srt(path: Path, cues: list[dict], duration: float) -> None:
    blocks = []
    previous_end = 0
    for cue in cues:
        start = max(previous_end, round(cue["start"] * 1000))
        end = min(round(duration * 1000), round(cue["end"] * 1000))
        text = cue_text(cue)
        if start >= end or not text:
            continue
        blocks.append(f"{len(blocks) + 1}\n{srt_time(start)} --> {srt_time(end)}\n{text}\n")
        previous_end = end
    if blocks:
        path.write_text("\n".join(blocks), encoding="utf-8")


def ass_time(seconds: float) -> str:
    value = round(max(seconds, 0) * 100)
    seconds, centiseconds = divmod(value, 100)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}.{centiseconds:02}"


def ass_color(hex_color: str) -> str:
    return f"&H{hex_color[5:7]}{hex_color[3:5]}{hex_color[1:3]}&"


def ass_text(text: str) -> str:
    # ASS syntax uses braces for overrides and backslashes for special sequences.
    return " ".join(text.translate(str.maketrans("{}\\", "｛｝＼")).split())


def dialogue(layer: int, begin: float, end: float, style: str, text: str) -> str:
    start_time, end_time = ass_time(begin), ass_time(end)
    if start_time == end_time:
        return ""
    return f"Dialogue: {layer},{start_time},{end_time},{style},,0,0,0,,{text}\n"


def highlight_colors(cues: list[dict], keywords: dict[str, str]) -> dict[tuple[int, int], str]:
    words = []
    for cue_index, cue in enumerate(cues):
        for word_index, word in enumerate(cue["words"]):
            for token in normalized_tokens(word["text"]):
                words.append((token, (cue_index, word_index), word["start"], word["end"]))

    matches = {}
    for term, color in sorted(keywords.items(), key=lambda item: -len(normalized_tokens(item[0]))):
        phrase = normalized_tokens(term)
        for start in range(len(words) - len(phrase) + 1):
            span = words[start:start + len(phrase)]
            if (
                [entry[0] for entry in span] == phrase
                and all(right[2] - left[3] <= .6 for left, right in zip(span, span[1:]))
            ):
                for _, position, _, _ in span:
                    matches.setdefault(position, color)
    return matches


def caption_position(cue: dict, faces: list[dict], height: int, vertical: bool) -> int:
    preferred = int(height * (.73 if vertical else .83))
    for face in faces:
        if face.get("face") and face["start"] <= cue["start"] < face["end"]:
            center = face.get("recommended", {}).get("captions_center_y")
            return int(center) if center is not None else preferred
    return preferred


def caption_ranges(begin: float, end: float, adjustments: list[dict]):
    relevant = [row for row in adjustments if row["inicio"] < end and begin < row["fim"]]
    points = sorted({begin, end, *(max(begin, row["inicio"]) for row in relevant),
                     *(min(end, row["fim"]) for row in relevant)})
    for start, stop in zip(points, points[1:]):
        options = {}
        for row in relevant:
            if row["inicio"] <= start < row["fim"]:
                options.update(row["visual"])
        yield start, stop, options


def caption_events(cues: list[dict], plan: dict, width: int, height: int,
                   faces: list[dict], size: int) -> list[str]:
    keywords = highlight_colors(cues, plan["destaques"])
    pop = {"reels": 108, "comercial": 105, "cinematografico": 102}[plan["estilo"]]
    adjustments = plan.get("ajustes_legenda", [])
    events = []
    for index, cue in enumerate(cues):
        words = cue["words"]
        texts = [ass_text(word["text"]) for word in words]
        y = caption_position(cue, faces, height, height > width)

        def emit(begin: float, end: float, current: int | None = None) -> None:
            if begin >= end:
                return
            for start, stop, options in caption_ranges(begin, end, adjustments):
                tags = ""
                if "tamanho" in options:
                    tags += rf"\fs{max(10, round(size * options['tamanho']))}"
                if "fonte" in options:
                    tags += rf"\fn{options['fonte']}"
                if "cor" in options:
                    tags += rf"\1c{ass_color(options['cor'])}"
                position = rf"{{\pos({width // 2},{y}){tags}}}"
                active = texts
                if current is not None:
                    active = texts.copy()
                    color = options.get("cor_ativa", keywords.get((index, current), plan["cor_legenda"]))
                    scale, milliseconds = {"dinamica": (115, 115), "suave": (103, 180),
                                           "fixa": (100, 0)}.get(options.get("animacao"), (pop, 135))
                    elapsed = round((start - begin) * 1000)
                    motion = ""
                    if elapsed < milliseconds:
                        at_start = round(scale + (100 - scale) * elapsed / milliseconds)
                        motion = rf"\fscx{at_start}\fscy{at_start}\t(0,{milliseconds - elapsed},\fscx100\fscy100)"
                    active[current] = rf"{{\1c{ass_color(color)}{motion}}}{texts[current]}{{\r{tags}}}"
                events.append(dialogue(0, start, stop, "Legenda", position + " ".join(active)))

        shown_from = cue["start"]
        for current, word in enumerate(words):
            next_start = words[current + 1]["start"] if current + 1 < len(words) else cue["end"]
            active_start = max(shown_from, min(word["start"], cue["end"]))
            active_end = min(next_start, cue["end"], max(word["end"], active_start + .06))
            emit(shown_from, active_start)
            if active_end <= active_start:
                shown_from = active_start
                continue
            emit(active_start, active_end, current)
            shown_from = active_end
        emit(shown_from, cue["end"])
    return events


def write_ass(path: Path, cues: list[dict], plan: dict, width: int, height: int,
              duration: float, faces: list[dict]) -> None:
    short_side = min(width, height)
    font_scale = {"reels": .056, "comercial": .051, "cinematografico": .043}[plan["estilo"]]
    size = max(12, round(short_side * font_scale))
    title_size = max(14, round(short_side * .066))
    margin = round(width * (.13 if height > width else .075))
    outline = max(1.0, round(short_side / 300, 1))
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Legenda,DejaVu Sans,{size},&H00FFFFFF,&H00FFFFFF,&H00101520,&H700F141F,-1,0,0,0,100,100,0,0,1,{outline},1.3,5,{margin},{margin},0,1
Style: Titulo,DejaVu Sans,{title_size},&H00FFFFFF,&H00FFFFFF,&H00101520,&H700F141F,-1,0,0,0,100,100,0,0,1,{outline},1.3,5,{margin},{margin},0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = caption_events(cues, plan, width, height, faces, size)
    for title in plan["titulos"]:
        begin = title["inicio"]
        end = min(duration, title["fim"])
        if begin >= end:
            continue
        center = int(height * title.get("altura", .22))
        for face in faces if "altura" not in title else ():
            if face.get("zone") and face["start"] < end and face["end"] > begin:
                candidate = face.get("recommended", {}).get("hook_center_y")
                if candidate is not None:
                    center = int(candidate)
                break
        offset = max(4, round(short_side * .022))
        fade = min(180, round((end - begin) * 250))
        motion = title.get("animacao", "deslizar")
        position = rf"\pos({width // 2},{center})"
        fade_tag = rf"\fad({fade},{fade})"
        if motion == "deslizar":
            position = rf"\move({width // 2},{center + offset},{width // 2},{center},0,240)"
        elif motion == "pulso":
            position += r"\fscx90\fscy90\t(0,185,\fscx100\fscy100)"
        elif motion == "fixa":
            fade_tag = ""
        effect = rf"{{{position}{fade_tag}}}"
        events.append(dialogue(1, begin, end, "Titulo", effect + ass_text(title["texto"])))
    path.write_text(header + "".join(events), encoding="utf-8")
