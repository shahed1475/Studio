"""Turns a screenplay (formats.py: a UGC-style ad, a cartoon episode, a short film) into a finished 3D film, on the processor, with no account and no download of pictures.

Each character is built from the words of its cast sheet and keeps that look and voice in every shot; the place, the time of day, the gesture and the mood of every line
come from the screenplay's own words (config/stage.json). Voices are made first; the mouths follow the sound of each voice; Blender draws the shots (scenes/run_stage.py);
the music and the weather are made by code (score.py), so nothing in the film belongs to anyone else. The result is a held draft: only the owner releases it.

A shot can say more than its words with an optional "stage" record: set, time, rain, lamp, boat, zoom (numbers, or [[share of the shot, value], ...]), lower (metres the camera looks below the face), focus (character ids),
side and, for a character, "actors": {id: {mark, poses, faces, eyes, heart, gift, lean, slump, nod, yaw}}.

    python stage.py film SCREENPLAY.json [--replace] [--draft]     # --draft: one picture of every shot, to look at before the full render
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

import config
import formats
import score

FILE = config.ROOT / "config" / "stage.json"
FPS, OUT_FPS = 12, 24  # drawn on twos, as hand-drawn animation is: half the drawing time, and the look suits these characters
SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
LEAD, GAP, TAIL = 0.35, 0.28, 0.45  # seconds before the first line, between lines and after the last one
WORKERS = max(1, min(3, (os.cpu_count() or 2) // 2))


@lru_cache(maxsize=1)
def cfg() -> dict:
    return json.loads(FILE.read_text())


def has(text: str, word: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text, re.I) is not None


def _first(text: str, table: dict, default):
    """The value of the table's word that comes first in the text."""
    hits = [(re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", text, re.I), v) for w, v in table.items()]
    hits = sorted((m.start(), -len(m.group()), i) for i, (m, _) in enumerate(hits) if m)
    return list(table.values())[hits[0][2]] if hits else default


# ---- from words to a cast
def figure(c: dict) -> dict:
    """The character's fixed body, from its look: the same words always give the same figure."""
    k, look = cfg(), str(c.get("look") or "")
    seed = sum(map(ord, str(c.get("id") or c.get("name") or "x")))
    phrases = [p.strip() for p in re.split(r"[,;.]", look) if p.strip()]
    hair = next((p for p in phrases if has(p, "hair") or any(has(p, w) for w in k["hair_styles"])), "")
    clothes = next((p for p in phrases if any(has(p, w) for w in k["clothes"])), "")
    top = _first(clothes, k["colours"], _first(look.replace(hair, ""), k["colours"], k["default_top"]))
    if re.search(r"\b(robot|android)\b", look, re.I):
        return {"kind": "robot", "top": top, "size": 1.0, "seed": seed, **(c.get("figure") or {})}
    child = re.search(r"\b(child|girl|boy|kid|little|years? old|year-old)\b", look, re.I) is not None and not re.search(r"\b([2-9]\d)[- ]years?[- ]old\b", look)
    out = {"kind": "person", "seed": seed, "size": 0.84 if child else 1.0, "skin": _first(look, k["skin"], k["default_skin"][seed % len(k["default_skin"])]),
           "hair": _first(hair, k["hair"], k["default_hair"]), "hair_style": _first(hair.replace("dark", "") or look, {s: s for s in k["hair_styles"]}, "short"), "top": top,
           "legs": (0.10, 0.14, 0.26), "glasses": has(look, "glasses"), "earrings": has(look, "earrings") or has(look, "earring"),
           "hood": has(look, "raincoat") or has(look, "hood"), "coat": any(has(look, w) for w in ("raincoat", "coat", "dress"))}
    curly = next((s for s in ("curly", "curls", "afro") if has(hair, s)), None)
    out["hair_style"] = k["hair_styles"].get(curly or out["hair_style"], "short")
    return {**out, **(c.get("figure") or {})}


def voice(c: dict, taken: set | None = None) -> dict:
    """The character's fixed voice: the first entry whose word its voice, role or look uses. With `taken`, a voice another character has is swapped for a like one (`also`)."""
    k = cfg()
    got = next((v for text in (str(c.get("voice") or ""), f"{c.get('role') or ''} {c.get('look') or ''}") for v in k["voices"] if any(has(text, w) for w in v["words"])), k["default_voice"])
    if taken is None:
        return got
    for name, edge in [(got["voice"], got["edge"]), *got.get("also", [])]:
        if name not in taken:
            taken.add(name)
            return got if name == got["voice"] else {**got, "voice": name, "edge": edge}
    return got


def voices(characters: list[dict]) -> dict:
    """{id: voice} for a whole cast, in the order of the cast sheet: two people of the same kind do not sound the same."""
    taken: set = set()
    return {c["id"]: voice(c, taken) for c in characters}


def pose(text: str) -> str:
    return next((name for name, pat in cfg()["poses"] if re.search(pat, text or "", re.I)), "rest")


def place(scene: dict, shot: dict) -> dict:
    """Set, time, rain and lamp for a shot, from its own words first and the scene's after."""
    k, own = cfg(), dict(shot.get("stage") or {})
    where, mood = str(scene.get("place") or ""), f"{scene.get('time') or ''} {scene.get('mood') or ''}"
    everything = f"{where} {mood} {shot.get('action') or ''}"
    got = {"set": next((p["set"] for p in k["places"] if any(has(where, w) for w in p["words"])), k["default_place"]),
           "time": next((t for t, ws in k["times"].items() if any(has(mood, w) for w in ws)), "day"),
           "rain": any(has(everything, w) for w in k["rain"]), "lamp": 1.0 if any(has(everything, w) for w in k["lamp_on"]) else 0.0, "boat": 0.0}
    return {**got, **{x: v for x, v in own.items() if x in got}}


# ---- voices
def _say(text: str, v: dict, delivery: str, out: Path) -> tuple[np.ndarray, list]:
    """One line as samples at score.HZ with its word times. The voice on this PC when it is there, else the online one."""
    import localvoice

    k = cfg()
    speed = float(v.get("speed", 1)) * k["deliveries"].get(delivery, 1.0)
    raw = out.with_suffix(".raw.wav")
    if localvoice.installed():
        samples, hz = localvoice._kokoro().create(text, voice=v["voice"], speed=round(min(1.7, max(0.6, speed)), 3), lang="en-gb" if v["voice"].startswith("b") else "en-us")
        score.save(np.asarray(samples), raw, hz)
    else:
        import asyncio

        import tts

        mp3 = out.with_suffix(".mp3")
        asyncio.run(tts._synth_line(text, mp3, {"voice": v["edge"], "rate": f"{round((speed - 1) * 100):+d}%", "pitch": "+0Hz"}))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-ac", "1", str(raw)], check=True)
    p = float(v.get("pitch", 1))
    fx = [f"aresample=48000,asetrate={round(48000 * p)},aresample={score.HZ},atempo={1 / p:.4f}"]
    if v.get("effect") == "robot":
        fx.append("aecho=0.8:0.7:9|17:0.35|0.22,tremolo=f=42:d=0.22,highpass=f=170")
    fx.append("highpass=f=70,acompressor=threshold=-20dB:ratio=2.5:attack=8:release=120")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af", ",".join(fx), "-ac", "1", "-ar", str(score.HZ), str(out)], check=True)
    x, _ = score.load(out)
    loud = np.sqrt(np.mean(x[np.abs(x) > 0.01] ** 2)) if (np.abs(x) > 0.01).any() else 1.0
    x = x * (0.13 / loud) * k["loudness"].get(delivery, 1.0)
    live = np.nonzero(np.abs(x) > 0.006)[0]
    if len(live):
        x = x[max(0, live[0] - 900): live[-1] + 3000]
    score.save(x, out)
    return x, localvoice.word_times(text, len(x) / score.HZ)


def mouth(x: np.ndarray, frames: int, start: float) -> list[float]:
    """How open the mouth is in each drawn frame, from the loudness of the voice there."""
    step, out = score.HZ / FPS, [0.0] * frames
    rms = []
    for f in range(frames):
        a = int(f * step - start * score.HZ)
        part = x[max(0, a): max(0, int(a + step))]
        rms.append(float(np.sqrt(np.mean(part**2))) if len(part) else 0.0)
    top = sorted(rms)[int(len(rms) * 0.97)] or max(rms) or 1.0
    for f, r in enumerate(rms):
        v = min(1.0, (r / top)) ** 0.75
        out[f] = round(v if v > 0.10 else 0.0, 3)
    for f in range(1, frames - 1):  # a mouth held equally open for long looks stuck: the middle of three alike closes a little
        if out[f - 1] > 0.5 and out[f] > 0.5 and out[f + 1] > 0.5 and f % 2:
            out[f] = round(out[f] * 0.62, 3)
    return out


# ---- the shot list
def plan(play: dict, work: Path, say=_say) -> list[dict]:
    """Every shot with its length, sound and everything Blender needs. Makes the voices (kept by their words, so a second run costs nothing)."""
    import checkpoint

    sound = voices(play["characters"])
    cast = {c["id"]: {"figure": figure(c), "voice": sound[c["id"]], "name": c.get("name", ""), "role": str(c.get("role") or "")} for c in play["characters"]}
    w, h = SIZES.get(play.get("aspect") or formats.card(play["format"])["aspect"], SIZES["16:9"])
    (work / "voice").mkdir(parents=True, exist_ok=True)
    shots, clock = [], 0.0
    for si, scene in enumerate(play["scenes"]):
        for hi, shot in enumerate(scene["shots"]):
            own, t, said = shot.get("stage") or {}, LEAD, []
            for line in shot.get("lines") or []:
                v = cast[line["speaker"]]["voice"]
                key = checkpoint.key_of("stage-voice", line["text"], [v, line.get("delivery")])
                wav = work / "voice" / f"{key[:20]}.wav"
                if wav.exists():
                    import localvoice

                    x, _ = score.load(wav)
                    words = localvoice.word_times(line["text"], len(x) / score.HZ)
                else:
                    x, words = say(line["text"], v, line.get("delivery", "normal"), wav)
                said.append({"who": line["speaker"], "at": t, "secs": len(x) / score.HZ, "samples": x, "words": words, "line": line})
                t += len(x) / score.HZ + GAP
            secs = t - GAP + TAIL if said else formats.ACTION_ONLY_SECONDS
            if isinstance(shot.get("seconds"), (int, float)) and shot["seconds"] > 0:
                secs = max(secs, float(shot["seconds"]))
            frames = max(2, round(secs * FPS))
            seen = [i for i in dict.fromkeys([*(s["who"] for s in said), *(own.get("actors") or {}), *(i for i, c in cast.items() if c["name"] and has(shot.get("action", ""), c["name"]))]) if i in cast]
            seen = [i for i in seen if cast[i]["role"] != "narrator"]
            if not seen and shot.get("camera") not in ("wide", "insert", "top_down") and "actors" not in own:
                seen = [next(i for i, c in cast.items() if c["role"] != "narrator")]
            actors = []
            for n, i in enumerate(seen):
                mine, extra = [s for s in said if s["who"] == i], (own.get("actors") or {}).get(i, {})
                first = (mine or said or [{"line": {}}])[0]["line"]
                poses = [[-1, pose(shot.get("action", "")) if not mine else "rest"], *([round(s["at"] - 0.15, 2), pose(s["line"].get("gesture", ""))] for s in mine)]
                faces = [[-1, first.get("emotion", "neutral") if mine else "neutral"], *([round(s["at"] - 0.1, 2), s["line"]["emotion"]] for s in mine)]
                open_ = np.max([mouth(s["samples"], frames, s["at"]) for s in mine], axis=0).tolist() if mine else []
                actors.append({"figure": cast[i]["figure"], "mark": n, "poses": poses, "faces": faces, "mouth": open_, **extra})
            focus = own.get("focus") or ([said[0]["who"]] if said and said[0]["who"] in seen else seen[:1])
            if shot.get("camera") == "two_shot":
                focus = own.get("focus") or seen[:2]
            at = place(scene, shot)
            shots.append({"id": f"{si + 1:02d}-{hi + 1:02d}", "start": clock, "secs": frames / FPS, "said": said, "beat": scene.get("beat", ""), "weather": own.get("sound"), "hum": own.get("hum"),
                          "job": {**at, "width": w // 2, "height": h // 2, "fps": FPS, "frames": frames, "samples": int(own.get("samples", 8)), "actors": actors,
                                  "exposure": own.get("exposure", 0.75 if at["set"] == "room" else 0.35),
                                  "camera": {"kind": shot.get("camera", "medium"), "focus": [seen.index(f) for f in focus if f in seen], **{x: own[x] for x in ("zoom", "side", "shift", "lower") if x in own}}}})
            clock += frames / FPS
    return shots


# ---- pictures
def blender_command(script: Path) -> list[str]:
    """Blender itself when it is installed (ccrender.BLENDER), else a Python that has the bpy package (`pip install bpy`, or $STAGE_PYTHON)."""
    import ccrender

    if ccrender.BLENDER.exists():
        return [str(ccrender.BLENDER), "-b", "-P", str(script), "--"]
    if os.environ.get("STAGE_PYTHON"):
        return [os.environ["STAGE_PYTHON"], str(script), "--"]
    if importlib.util.find_spec("bpy"):
        return [sys.executable, str(script), "--"]
    raise FileNotFoundError("Blender is not installed: put it in ~/tools/blender, or run: pip install bpy")


def draw(shots: list[dict], work: Path, only_middle: bool = False, run=subprocess.run, say=print) -> None:
    """Draw every shot; frames already there are kept. A shot whose record changed is drawn again from the start."""
    import checkpoint

    script = config.ROOT / "scenes" / "run_stage.py"
    command = blender_command(script)
    version = checkpoint.key_of("stage-code", *[(config.ROOT / "scenes" / f).read_text() for f in ("run_stage.py", "actors.py", "sets.py", "kit.py")])

    def one(s: dict) -> None:
        job = {**s["job"], "code": version}
        key = checkpoint.key_of("stage-shot", json.dumps(job, sort_keys=True))[:16]
        folder = work / "shots" / f"{s['id']}-{key}"
        folder.mkdir(parents=True, exist_ok=True)
        s["folder"] = folder
        n = job["frames"]
        want = [int(n * 0.6)] if only_middle else list(range(n))
        if all((folder / f"f_{f:04d}.png").is_file() for f in want):
            return
        js = folder / "shot.json"
        js.write_text(json.dumps({**job, "out_dir": str(folder), **({"only": want} if only_middle else {})}))
        p = run([*command, str(js)], capture_output=True, text=True, timeout=7200)
        if "STAGE_DONE" not in (p.stdout or "") or not all((folder / f"f_{f:04d}.png").is_file() for f in want):
            raise RuntimeError(f"shot {s['id']} was not drawn: " + ((p.stdout or "") + (p.stderr or ""))[-900:])
        say(f"  shot {s['id']}: {len(want)} pictures")

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(one, shots))


# ---- sound
def songs() -> list[list[str]]:
    """[[name, what it is for], ...] the owner can choose from, for the whole film."""
    return [[name, m["label"]] for name, m in cfg()["music"].items() if m.get("label")]


def song(play: dict) -> str:
    """The film's one chosen song, or "" when the music follows the story."""
    name = str(play.get("music") or "")
    if name and name not in dict(songs()):
        raise ValueError(f"no song called {name!r}; choose one of {', '.join(n for n, _ in songs())}")
    return name


def soundtrack(play: dict, shots: list[dict], out: Path, seed: int) -> Path:
    """Voices over music and weather; the music steps back while someone speaks."""
    total = shots[-1]["start"] + shots[-1]["secs"]
    n = int(total * score.HZ) + 1
    said, air, k = np.zeros((n, 2)), np.zeros((n, 2)), cfg()
    parts: list[list] = []
    for s in shots:
        for v in s["said"]:
            a = int((s["start"] + v["at"]) * score.HZ)
            x = v["samples"][: n - a]
            said[a:a + len(x)] += x[:, None]
        mood = song(play) or k["moods"].get(s["beat"], "gentle")
        if parts and parts[-1][0] == mood:
            parts[-1][1] += s["secs"]
        else:
            parts.append([mood, s["secs"]])
        kinds = s["weather"] if s["weather"] is not None else {"room": ["room"], "street": ["room"], "boat": ["sea"], "lighthouse": ["sea", "wind"], "outdoors": ["wind"], "lamp_room": ["wind"]}.get(s["job"]["set"], [])
        kinds = [*kinds, *(["rain"] if s["job"]["rain"] else [])]
        a, edge = int(s["start"] * score.HZ), int(0.12 * score.HZ)
        for kind in kinds:
            x = score.weather(kind, s["secs"], seed + len(kind))[: n - a]
            x[:edge] *= np.linspace(0, 1, edge)[:, None]
            x[-edge:] *= np.linspace(1, 0, edge)[:, None]
            inside = 0.45 if s["job"]["set"] == "lamp_room" else 1.0
            air[a:a + len(x)] += x * (0.085 if kind == "rain" else 0.075) * inside
        for at, up in s["hum"] or []:
            x = score.hum(bool(up))
            b = int((s["start"] + at * s["secs"]) * score.HZ)
            x = x[: max(0, n - b)]
            air[b:b + len(x)] += x * 0.28
    bed = score.music([tuple(p) for p in parts], k["music"], seed)[:n]
    bed = np.pad(bed, ((0, n - len(bed)), (0, 0)))
    level = np.abs(said).max(axis=1)
    size = int(0.35 * score.HZ)
    talking = np.convolve((level > 0.01).astype(np.float32)[::64], np.ones(size // 64 * 2) / (size // 64 * 2), "same")
    duck = np.interp(np.arange(n), np.arange(len(talking)) * 64, np.clip(talking * 1.6, 0, 1))
    music = bed * (0.20 * (1 - 0.62 * duck))[:, None]
    mix = said + air + music
    raw = score.save(mix / max(1.0, np.abs(mix).max() / 0.97), out.with_suffix(".raw.wav"))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af", "loudnorm=I=-14.5:TP=-1.5:LRA=9", "-ar", "48000", "-c:a", "aac", "-b:a", "192k", str(out)], check=True)
    raw.unlink()
    return out


# ---- words on the picture
def _ass(play: dict, shots: list[dict], size: tuple[int, int], label: str) -> str:
    """Captions (big and short for a tall video, one quiet line for a wide one), the film's title, and the label that says the people are not real."""
    w, h = size
    tall = h > w
    st = lambda name, px, color, edge, align, v, bold=1: f"Style: {name},DejaVu Sans,{px},{color},&H00101010,&H78000000,{bold},1,{edge},{2 if tall else 1},{align},{70 if tall else 200},{70 if tall else 200},{v}"
    head = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 0", "", "[V4+ Styles]",
            "Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,BackColour,Bold,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV",
            st("Cap", 82 if tall else 46, "&H00FFFFFF", 7 if tall else 3, 2, 400 if tall else 58, 1 if tall else 0), st("Title", 96 if tall else 92, "&H00FFFFFF", 0, 5, 0), st("Tag", 30 if tall else 26, "&H40FFFFFF", 2, 7, 60 if tall else 34, 0),
            "", "[Events]", "Format: Layer,Start,End,Style,Text"]
    ts = lambda t: f"{int(t // 3600)}:{int(t // 60) % 60:02d}:{t % 60:05.2f}"
    rows = []
    for s in shots:
        for v in s["said"]:
            base, words = s["start"] + v["at"], [x[2] for x in v["words"]]
            shown = v["line"]["text"].split()
            shown = shown if len(shown) == len(words) else words
            step = 3 if tall else 9
            groups = [list(range(i, min(i + step, len(shown)))) for i in range(0, len(shown), step)]
            if len(groups) > 1 and len(groups[-1]) == 1:
                groups[-2] += groups.pop()
            for g, nxt in zip(groups, [*groups[1:], None]):
                a, b = base + v["words"][g[0]][0] - 0.05, (base + v["words"][nxt[0]][0] - 0.06) if nxt else base + v["secs"] + 0.2
                text = " ".join(shown[i] for i in g)
                rows.append(f"Dialogue: 0,{ts(max(0, a))},{ts(b)},Cap,{'{' + chr(92) + 'fscx88' + chr(92) + 'fscy88' + chr(92) + 't(0,90,' + chr(92) + 'fscx100' + chr(92) + 'fscy100)}' if tall else ''}{text}")
    end = shots[-1]["start"] + shots[-1]["secs"]
    if label:
        rows.append(f"Dialogue: 1,{ts(0)},{ts(min(end, 6.0) if not tall else end)},Tag,{label}")
    return "\n".join([*head, *rows]) + "\n"


def assemble(play: dict, shots: list[dict], work: Path, out: Path, label: str) -> Path:
    import render

    w, h = shots[0]["job"]["width"] * 2, shots[0]["job"]["height"] * 2
    sound = soundtrack(play, shots, work / "sound.m4a", sum(map(ord, str(play.get("title") or "x"))) % 997)
    ass = work / "words.ass"
    ass.write_text(_ass(play, shots, (w, h), label))

    def clip(s):
        mp4 = s["folder"] / "clip.mp4"
        n = s["job"]["frames"] * (OUT_FPS // FPS)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(s["folder"] / "f_%04d.png"), "-vf",
                        f"fps={OUT_FPS},scale={w}:{h}:flags=lanczos,unsharp=5:5:0.5,setsar=1,format=yuv420p", "-frames:v", str(n), "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", str(mp4)], check=True)
        return mp4

    with ThreadPoolExecutor(WORKERS) as ex:
        clips = list(ex.map(clip, shots))
    lst = work / "clips.txt"
    lst.write_text("".join(f"file '{c.as_posix()}'\n" for c in clips))
    total = shots[-1]["start"] + shots[-1]["secs"]
    fade = f"fade=t=in:st=0:d={0.7 if w > h else 0.01},fade=t=out:st={total - (0.9 if w > h else 0.01):.2f}:d={0.9 if w > h else 0.01}"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(sound), "-vf", f"{fade},ass={ass.name}", "-map", "0:v", "-map", "1:a",
                    *render._venc("18", "medium"), "-pix_fmt", "yuv420p", "-c:a", "copy", "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)], check=True, cwd=work)
    return out


def sheet(shots: list[dict], out: Path) -> Path:
    """One picture of every shot on one page."""
    from PIL import Image

    pics = [Image.open(next(iter(sorted(s["folder"].glob("f_*.png"))[-1:]))).convert("RGB") for s in shots]
    w = 420
    pics = [p.resize((w, round(w * p.height / p.width))) for p in pics]
    cols = 4
    h = pics[0].height
    page = Image.new("RGB", (cols * w, -(-len(pics) // cols) * h))
    for i, p in enumerate(pics):
        page.paste(p, (i % cols * w, i // cols * h))
    page.save(out)
    return out


def film(play: dict, out_root: Path | None = None, replace: bool = False, draft: bool = False, brief: dict | None = None) -> Path:
    """The whole film as a held draft in output/. draft=True stops after one picture of every shot (work/sheet.jpg)."""
    import numbershort
    import records

    issues = formats.lint(play, brief)
    if not formats.ok(issues):
        raise ValueError("; ".join(f"{i['where']}: {i['what']}" for i in issues if i["severity"] == "error"))
    folder = (out_root or config.OUT) / (play.get("slug") or numbershort.slug_of(play["title"]))
    record = folder / "meta.json"
    if record.exists():
        if not (replace and records.read(folder).get("built_by") == "stage"):
            raise FileExistsError(f"{folder.name} exists (pass --replace to rebuild a film this tool made)")
    work = folder / "work"
    work.mkdir(parents=True, exist_ok=True)
    shots = plan(play, work)
    draw(shots, work, only_middle=draft)
    if draft:
        return sheet(shots, work / "sheet.jpg")
    people = [c for c in play["characters"] if c.get("role") != "narrator"]
    label = "AI-made character and voice" if play["format"] == "ugc_ad" else ""
    assemble(play, shots, work, folder / "video.mp4", label)
    total = shots[-1]["start"] + shots[-1]["secs"]
    lines = [v["line"]["text"] for s in shots for v in s["said"]]
    credit = "3D characters, places, music and sound made by code in the studio (Blender); synthetic voices"
    meta = {"title": play["title"], "format": "short" if shots[0]["job"]["height"] > shots[0]["job"]["width"] else "doc", "kind": play["format"], "built_by": "stage", "hold": True,
            "hold_reason": "a 3D film made by stage.py: the owner watches it and releases it", "lines": [{"text": t, "visual": ""} for t in lines],
            "description": f"{play.get('logline', '')}\n\n{credit}.", "tags": play.get("tags", []), "sources": [], "credits": [credit], "screenplay": play, "seconds": round(total, 1),
            "characters": [c.get("name") for c in people], "ai_disclosure": True, "warnings": [f"{i['where']}: {i['what']}" for i in issues]}
    if record.exists():
        records.save(folder, meta)
    else:
        records.create(folder, meta)
    return folder


KINDS = {"ugc": "ugc_ad", "cartoon": "cartoon_episode", "film": "short_film"}


def brief_for(idea: str, kind: str) -> dict:
    """What the screenplay writer is told: the idea, who watches, and what the 3D stage can draw, so it never asks for a place or a crowd that is not there."""
    import audience

    places = {"lamp_room": "the lamp room of a lighthouse", "lighthouse": "a cliff with a lighthouse", "boat": "a small boat at sea", "street": "a city street", "room": "a room at home with a desk",
              "outdoors": "hills and trees"}
    brief = {"idea": idea, "viewers": audience.for_writer(), "length": "60 to 75 seconds" if kind == "cartoon" else "20 to 35 seconds" if kind == "ugc" else "about two minutes",
             "can_be_drawn": {"places": [places.get(p["set"], p["set"]) for p in cfg()["places"]], "characters": "one to three people or robots, each with a clear look: age, hair, clothes with colours",
                              "gestures": sorted(n for n, _ in cfg()["poses"]), "times": ["day", *cfg()["times"]], "weather": "clear or rain"}}
    if kind == "ugc":
        brief.update(product=idea, claims=[], fictional_persona=False, note="The presenter is made by a computer and says so on screen. Show what the product does; no personal history, no numbers.")
    return brief


def make(idea: str, kind: str = "cartoon", chat=None, music: str = "") -> Path:
    """An idea in a few words to a finished held draft: the writer's screenplay, checked by formats.lint, then the film."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    if not idea.strip():
        raise ValueError("say in a few words what the film is about")
    song({"music": music})  # a song nobody has stops here, before any model call
    blender_command(config.ROOT / "scenes" / "run_stage.py")  # no Blender, no model call
    brief = brief_for(idea.strip(), kind)
    got = formats.write(KINDS[kind], brief, chat)
    if not got["ok"]:
        raise ValueError("the screenplay did not pass its checks: " + "; ".join(i["what"] for i in got["issues"] if i["severity"] == "error")[:400])
    print(f"Screenplay ready: {got['screenplay'].get('title')}, about {got['seconds']:.0f} seconds. Making voices, then pictures: this takes a while.")
    return film({**got["screenplay"], "music": music}, brief=brief)


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] != "film":
        print(__doc__)
        return 2
    play = formats._read_json(argv[1], "screenplay")
    print("made:", film(play, replace="--replace" in argv, draft="--draft" in argv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
