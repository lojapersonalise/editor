"""Inspect local media and call the video tools configured by this repository."""

import json
import math
import os
import re
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

from legendas import normalized_tokens


REPOSITORY = Path(__file__).resolve().parents[4]
RATES = (24, 25, 30, 48, 50, 60)
FORMATS = {"9:16": (1080, 1920), "16:9": (1920, 1080), "4:5": (1080, 1350), "1:1": (1080, 1080)}


class EditError(RuntimeError):
    pass


def run(args, *, cwd: Path | None = None) -> subprocess.CompletedProcess:
    result = subprocess.run([str(value) for value in args], cwd=cwd, capture_output=True,
                            encoding="utf-8", errors="replace")
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise EditError(f"{Path(args[0]).name} falhou ({result.returncode}).\n{detail[-2400:]}")
    return result


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise EditError(f"Esperava um objeto JSON em {path}")
    return value


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(encoded)
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


class Tools:
    def __init__(self, *, speech: bool = True) -> None:
        workspace = Path(os.environ.get("EDITOR_WORKDIR", "/workspace/work/video-editor")).expanduser()
        skill = Path(os.environ.get("EDITONNY_SKILL_DIR", Path.home() / ".agents/skills/editonny"))
        if not (skill / "engine/uv.lock").is_file():
            skill = Path("/workspace/editonny-package/skills/editonny")
        self.engine = skill.resolve() / "engine"
        self.engine_python = self.engine / ".venv/bin/python"
        self.whisper_python = workspace / "whisper-env/bin/python"
        if (
            not self.engine_python.is_file()
            or (speech and (not self.whisper_python.is_file() or not (workspace / "models/ggml-small.bin").is_file()))
        ):
            print("Preparando o ambiente de vídeo.", flush=True)
            run(["bash", REPOSITORY / "tools/video/preparar.sh"], cwd=REPOSITORY)
        if not self.engine_python.is_file():
            raise EditError("Use o ambiente do projeto que contém o motor do Editonny.")

    def helper(self, name: str, *args) -> subprocess.CompletedProcess:
        return run([self.engine_python, "-B", self.engine / "helpers" / name, *args])

    def transcribe(self, video: Path, destination: Path) -> dict | None:
        level = run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", video, "-map", "0:a:0",
                     "-af", "volumedetect", "-f", "null", "-"])
        peak = re.search(r"max_volume:\s*(-?[\d.]+) dB", level.stderr)
        if peak and float(peak[1]) <= -85:
            return None
        try:
            run([self.whisper_python, "-B", REPOSITORY / "tools/video/transcrever.py", video, destination])
        except EditError as error:
            if "não encontrou fala" in str(error) or "não contém amostras de áudio" in str(error):
                return None
            raise
        return read_json(destination)


def duration_number(*values) -> float:
    for value in values:
        try:
            seconds = float(value)
        except (ValueError, TypeError):
            continue
        if math.isfinite(seconds) and seconds > 0:
            return seconds
    raise EditError("O FFprobe não encontrou uma duração utilizável.")


def probe(path: Path) -> dict:
    result = run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", path])
    metadata = json.loads(result.stdout)
    streams = metadata.get("streams", [])
    video = next((row for row in streams if row["codec_type"] == "video"
                  and not row.get("disposition", {}).get("attached_pic")), None)
    if not video or not video.get("width") or not video.get("height"):
        raise EditError(f"Arquivo sem faixa de vídeo utilizável: {path}")
    audio = next((row for row in streams if row["codec_type"] == "audio"), None)
    width, height = video["width"], video["height"]
    ratio = video.get("sample_aspect_ratio", "1:1")
    try:
        width = round(width * float(Fraction(ratio.replace(":", "/")))) or width
    except (ValueError, ZeroDivisionError):
        pass
    rotation = next((row["rotation"] for row in video.get("side_data_list", []) if "rotation" in row),
                    video.get("tags", {}).get("rotate", 0))
    rotation = round(float(rotation)) % 360
    if rotation in (90, 270):
        width, height = height, width
    try:
        fps = float(Fraction(video.get("avg_frame_rate", "0/0")))
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    return {
        "duracao": duration_number(video.get("duration"), metadata.get("format", {}).get("duration")),
        "largura": width, "altura": height, "rotacao": rotation, "fps": fps,
        "codec_video": video.get("codec_name"), "pixels": video.get("pix_fmt"),
        "hdr": video.get("color_transfer") in ("arib-std-b67", "smpte2084"),
        "audio": bool(audio), "codec_audio": audio.get("codec_name") if audio else None,
        "taxa_audio": int(audio.get("sample_rate", 0)) if audio else 0,
    }


def scene_changes(path: Path, duration: float) -> list[float]:
    result = run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", path, "-map", "0:v:0",
                  "-an", "-vf", "scale=320:-2,select='gt(scene,0.035)',showinfo", "-f", "null", "-"])
    return sorted({round(float(mark), 3) for mark in re.findall(r"pts_time:(\d+(?:\.\d+)?)", result.stderr)
                   if 0 < float(mark) < duration})


def silences(path: Path, duration: float, threshold: float) -> list[list[float]]:
    result = run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", path, "-map", "0:a:0",
                  "-af", f"silencedetect=noise={threshold:.1f}dB:d=0.28", "-f", "null", "-"])
    pauses = []
    start = None
    for label, value in re.findall(r"silence_(start|end):\s*(-?[\d.eE+-]+)", result.stderr):
        time = min(duration, max(0.0, float(value)))
        if label == "start":
            start = time
        elif start is not None and time > start:
            pauses.append([round(start, 4), round(time, 4)])
            start = None
    if start is not None and duration - start > .28:
        pauses.append([round(start, 4), round(duration, 4)])
    return pauses


def repeated_phrases(words: list[dict]) -> list[dict]:
    tokens = [normalized_tokens(word["text"]) for word in words]
    matches = []
    index = 0
    while index + 5 < len(tokens):
        for size in range(min(8, (len(tokens) - index) // 2), 2, -1):
            repeat = index + size
            if (
                tokens[index:repeat] == tokens[repeat:repeat + size]
                and len({tuple(token) for token in tokens[index:repeat]}) > 1
                and words[repeat]["start"] - words[repeat - 1]["end"] < 3.0
            ):
                matches.append({
                    "texto": " ".join(word["text"] for word in words[index:repeat]),
                    "primeiro": [words[index]["start"], words[repeat - 1]["end"]],
                    "segundo": [words[repeat]["start"], words[repeat + size - 1]["end"]],
                })
                index = repeat + size - 1
                break
        index += 1
    return matches


def review_frames(duration: float, scenes: list[float]) -> list[float]:
    marks = [duration * fraction for fraction in (.03, .22, .45, .70, .92)]
    stride = max(1, math.ceil(len(scenes) / 5))
    marks.extend(min(duration - .03, scene + .08) for scene in scenes[::stride])
    return sorted({round(max(0.0, time), 3) for time in marks})


def signature(path: Path) -> list[int]:
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def inspect_file(tools: Tools, path: Path, work: Path, source_id: str) -> dict:
    facts = probe(path)
    duration = facts["duracao"]
    scenes = scene_changes(path, duration)
    sheet = work / f"quadros-{source_id}.png"
    tools.helper("contact_sheet.py", path, "--times", *review_frames(duration, scenes),
                 "--cols", 5, "--tile-width", 230, "-o", sheet)
    transcript_path = work / f"fala-{source_id}.json"
    transcript = tools.transcribe(path, transcript_path) if facts["audio"] else None
    words = transcript["words"] if transcript else []
    noise = {}
    threshold = -42.0
    if facts["audio"]:
        noise = json.loads(tools.helper("noise_check.py", path, "--edit-dir", work, "--json").stdout)["videos"][0]
        floor, voice = noise.get("noise_db"), noise.get("speech_db")
        if floor is not None and voice is not None and noise.get("noise_from") == "pauses":
            threshold = min(-34.0, max(-52.0, min(floor + 8.0, voice - 18.0)))
    return {
        **facts, "id": source_id, "arquivo": str(path), "assinatura": signature(path),
        "mudancas_de_cena": scenes, "folha_de_contato": sheet.name,
        "transcricao": transcript_path.name if transcript else None, "palavras": len(words),
        "possiveis_repeticoes": repeated_phrases(words), "ruido": noise,
        "limiar_de_pausa_db": threshold, "pausas": silences(path, duration, threshold) if facts["audio"] else [],
    }


def measurable_loudness(path: Path) -> bool:
    result = run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", path, "-map", "0:a:0",
                  "-af", "loudnorm=I=-14:TP=-1.6:LRA=11:print_format=json", "-f", "null", "-"])
    match = re.search(r'"input_i"\s*:\s*"([^"]+)"', result.stderr)
    return bool(match and math.isfinite(float(match[1])))


def verify(path: Path, width: int, height: int, fps: int, duration: float, expect_audio: bool) -> dict:
    facts = probe(path)
    if (facts["largura"], facts["altura"], facts["codec_video"], facts["pixels"]) != (width, height, "h264", "yuv420p"):
        raise EditError("O MP4 exportado não tem a resolução ou o codec esperado.")
    if abs(facts["fps"] - fps) > .1 or abs(facts["duracao"] - duration) > 2.0 / fps:
        raise EditError("O MP4 exportado diverge da duração ou da taxa de quadros da montagem.")
    if expect_audio and (facts["codec_audio"] != "aac" or facts["taxa_audio"] != 48000):
        raise EditError("A faixa AAC de 48 kHz esperada está ausente.")
    run(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-i", path, "-map", "0:v:0", "-map", "0:a:0?",
         "-f", "null", "-"])
    return facts
