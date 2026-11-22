"""Apply local timing edits to approved media and project the stored timing onto the result."""

from dataclasses import dataclass
from pathlib import Path

from midia import EditError, run


@dataclass(frozen=True)
class Piece:
    start: int
    end: int
    output: int
    hold: int = 0

    @property
    def frames(self) -> int:
        return self.hold or self.end - self.start


def pieces_for(operations: list[dict], fps: int, frames: int) -> list[Piece]:
    edits = []
    for row in operations:
        begin = min(frames, round(row["inicio"] * fps))
        end = min(frames, round(row["fim"] * fps))
        hold = max(1, round(row["segundos"] * fps)) if row["tipo"] == "pausa" else 0
        if not hold and end <= begin:
            raise EditError("O corte precisa remover ao menos um quadro.")
        edits.append((begin, begin if hold else end, hold))

    result = []
    cursor = output = 0
    for begin, end, hold in sorted(edits):
        if begin < cursor:
            raise EditError("As alterações de tempo se sobrepõem. Use limites separados.")
        if begin > cursor:
            result.append(Piece(cursor, begin, output))
            output += begin - cursor
        if hold:
            picture = min(frames - 1, max(0, begin - 1))
            result.append(Piece(picture, picture + 1, output, hold))
            output += hold
        cursor = end
    if cursor < frames:
        result.append(Piece(cursor, frames, output))
    if not any(not piece.hold for piece in result):
        raise EditError("Mantenha pelo menos um quadro do vídeo.")
    return result


def render_pieces(source: Path, destination: Path, pieces: list[Piece], fps: int, audio: bool) -> None:
    filters = []
    outputs = []
    for index, piece in enumerate(pieces):
        video = (f"[0:v]trim=start_frame={piece.start}:end_frame={piece.end},setpts=PTS-STARTPTS")
        if piece.hold > 1:
            video += f",tpad=stop_mode=clone:stop={piece.hold - 1}"
        filters.append(f"{video}[v{index}]")
        outputs.append(f"[v{index}]")
        if audio:
            unit = 48000 // fps
            samples = piece.frames * unit
            if piece.hold:
                audio_filter = f"anullsrc=r=48000:cl=stereo,atrim=end_sample={samples}"
            else:
                audio_filter = (f"[0:a]atrim=start_sample={piece.start * unit}:end_sample={piece.end * unit},"
                                f"asetpts=PTS-STARTPTS,apad=whole_len={samples},atrim=end_sample={samples}")
            filters.append(f"{audio_filter}[a{index}]")
            outputs.append(f"[a{index}]")
    filters.append("".join(outputs) + f"concat=n={len(pieces)}:v=1:a={int(audio)}[vseq]"
                   + ("[audio]" if audio else ""))
    filters.append(f"[vseq]settb=1/{fps},setpts=N[video]")
    graph = destination.with_suffix(".ffgraph")
    graph.write_text(";\n".join(filters), encoding="utf-8")
    args = ["ffmpeg", "-v", "error", "-nostdin", "-filter_complex_threads", "1", "-i", source,
            "-/filter_complex", graph, "-map", "[video]", "-r", str(fps), "-pix_fmt", "yuv420p",
            "-c:v", "libx264", "-preset", "fast", "-crf", "16", "-threads", "2",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
    if audio:
        args += ["-map", "[audio]", "-c:a", "aac", "-ar", "48000", "-b:a", "192k"]
    run([*args, "-movflags", "+faststart", destination])


def mapped_intervals(begin: float, end: float, pieces: list[Piece], fps: int):
    for piece in pieces:
        if piece.hold:
            continue
        left, right = max(begin, piece.start / fps), min(end, piece.end / fps)
        if right > left:
            yield left, right, (piece.output - piece.start) / fps


def project_intervals(rows: list[dict], pieces: list[Piece], fps: int,
                      start: str = "inicio", end: str = "fim") -> list[dict]:
    projected = []
    for row in rows:
        parts = list(mapped_intervals(row[start], row[end], pieces, fps))
        if parts:
            left, _, first_shift = parts[0]
            _, right, last_shift = parts[-1]
            projected.append({**row, start: round(left + first_shift, 6), end: round(right + last_shift, 6)})
    return projected


def project_transitions(rows: list[dict], pieces: list[Piece], fps: int) -> list[dict]:
    result = []
    for row in rows:
        frame = round(row["tempo"] * fps)
        for piece in pieces:
            if not piece.hold and piece.start <= frame < piece.end:
                result.append({**row, "tempo": round((piece.output + frame - piece.start) / fps, 6)})
                break
    return result


def project_words(words: list[dict], begin: float, end: float, shift: float) -> list[dict]:
    return [
        {**word, "start": round(max(begin, word["start"]) + shift, 6),
         "end": round(min(end, word["end"]) + shift, 6)}
        for word in words if max(begin, word["start"]) < min(end, word["end"])
        and begin <= (word["start"] + word["end"]) / 2 < end
    ]


def project_cues(cues: list[dict], pieces: list[Piece], fps: int) -> list[dict]:
    result = []
    for cue in cues:
        for begin, end, shift in mapped_intervals(cue["start"], cue["end"], pieces, fps):
            words = project_words(cue["words"], begin, end, shift)
            if words:
                result.append({**cue, "start": round(begin + shift, 6), "end": round(end + shift, 6),
                               "text": " ".join(word["text"] for word in words), "words": words})
    return result


def project_timeline(timeline: dict, pieces: list[Piece]) -> dict:
    fps = timeline["fps"]
    segments = []
    ids: dict[str, int] = {}
    reserved = {row["id"] for row in timeline["segments"]}
    for piece in pieces:
        if piece.hold:
            identifier = f"pausa-{len(segments) + 1:04d}"
            while identifier in reserved:
                identifier += "-nova"
            reserved.add(identifier)
            segments.append({
                "id": identifier, "source": None, "frames": piece.frames,
                "out_start_frame": piece.output, "out_end_frame": piece.output + piece.frames,
                "out_start": round(piece.output / fps, 6), "out_end": round((piece.output + piece.frames) / fps, 6),
            })
            continue
        for row in timeline["segments"]:
            begin = max(piece.start, row["out_start_frame"])
            end = min(piece.end, row["out_end_frame"])
            if begin >= end:
                continue
            first = piece.output + begin - piece.start
            last = first + end - begin
            left = (begin - row["out_start_frame"]) / fps
            identifier = row["id"]
            count = ids.get(identifier, 0) + 1
            if count > 1:
                while f"{identifier}-{count}" in reserved:
                    count += 1
                reserved.add(f"{identifier}-{count}")
            ids[identifier] = count
            segment = {**row, "id": identifier if count == 1 else f"{identifier}-{count}", "frames": last - first,
                       "out_start_frame": first, "out_end_frame": last,
                       "out_start": round(first / fps, 6), "out_end": round(last / fps, 6)}
            if row.get("source"):
                origin = row["src_start"] + left
                segment.update(src_start=round(origin, 6), src_end=round(origin + (end - begin) / fps, 6),
                               audio_src_start=round(row["audio_src_start"] + left, 6),
                               audio_out_start=segment["out_start"], audio_out_end=segment["out_end"])
            segments.append(segment)
    total = pieces[-1].output + pieces[-1].frames
    return {**timeline, "segments": segments, "frames": total, "duration": round(total / fps, 6)}
