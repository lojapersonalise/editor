"""Transcribe Portuguese locally and write the Editonny word-timing format."""

import argparse
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from pywhispercpp.model import Model

SAMPLE_RATE = 16000
DEFAULT_EDITOR_DIR = Path("/workspace/work/video-editor")


def transcribe(media: Path, model_path: Path) -> dict:
    pcm = subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-i", str(media), "-map", "0:a:0",
         "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"],
        capture_output=True,
        check=True,
    ).stdout
    if not pcm:
        raise ValueError("O vídeo não contém amostras de áudio.")
    samples = np.frombuffer(pcm, dtype="<f4")
    duration = len(samples) / SAMPLE_RATE
    threads = min(4, len(os.sched_getaffinity(0)))
    model = Model(
        str(model_path), language="pt", translate=False, n_threads=threads,
        context_params={"use_gpu": False},
        params_sampling_strategy=1, beam_search={"beam_size": 5, "patience": 1.0},
        token_timestamps=True, split_on_word=True, max_len=1,
        print_progress=False, redirect_whispercpp_logs_to=None,
    )
    words = []
    for segment in model.transcribe(samples, extract_probability=True):
        text = segment.text.strip()
        start = max(0.0, segment.t0 / 100)
        end = min(duration, segment.t1 / 100)
        if not text:
            continue
        if words and not any(letter.isalnum() for letter in text):
            words[-1]["text"] += text
            continue
        if end <= start:
            continue
        word = {"text": text, "start": round(start, 3), "end": round(end, 3)}
        if math.isfinite(segment.probability):
            word["prob"] = round(float(segment.probability), 3)
        words.append(word)
    if not words:
        raise ValueError("O Whisper não encontrou fala para legendar.")
    return {
        "source": str(media),
        "stem": media.stem,
        "language": "pt",
        "engine": "whisper.cpp/small",
        "duration": round(duration, 3),
        "text": " ".join(word["text"] for word in words),
        "words": words,
    }


def main() -> None:
    editor_dir = Path(os.environ.get("EDITOR_WORKDIR", DEFAULT_EDITOR_DIR))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path, help="Arquivo JSON com tempos por palavra.")
    args = parser.parse_args()
    model_path = editor_dir / "models/ggml-small.bin"
    if not args.video.is_file() or not model_path.is_file():
        parser.error("Informe um vídeo existente e rode preparar.sh para obter o modelo.")
    if args.output.suffix.lower() != ".json" or args.output.resolve() == args.video.resolve():
        parser.error("O caminho de saída deve apontar para um arquivo JSON distinto do vídeo.")
    try:
        transcript = transcribe(args.video.resolve(), model_path.resolve())
    except subprocess.CalledProcessError as error:
        parser.exit(1, error.stderr.decode("utf-8", errors="replace"))
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.output.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(transcript, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.close()
            temporary.replace(args.output)
        finally:
            temporary.unlink(missing_ok=True)
    print(f"{len(transcript['words'])} palavras · {transcript['duration']:.2f} s · {args.output}")


if __name__ == "__main__":
    main()
