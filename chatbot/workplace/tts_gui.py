"""llama.cpp TTS client (Gradio) — single-file GUI for tweaking every TTS parameter.

Talks to any llama-server instance exposing an OpenAI-compatible
``/v1/audio/speech`` endpoint. The usual workflow is to stop the LLM server and
launch a TTS model instead (run_server/drama-3.bash, zonos-3.bash, ...), so this
UI is model-agnostic:

- Connection panel: editable base URL, "Check server" (which model is loaded,
  its capabilities) and a "Test TTS" probe that explains an HTTP 501 ("the
  loaded model is not a TTS model") instead of failing silently at Speak time.
- Request-level params: speaker-tag palette + auto-tag, reference-clip voice
  cloning with a persistent voice library, speed, voice override, max output
  duration, and long-text chunking with inter-chunk pauses.
- Server runtime defaults via GET/POST /props (the same knobs the llama-server
  web UI edits); runtime only, they reset when the server restarts. Launch-time
  flags (--tts-lang, --tts-voice, model choice) still live in run_server/*.bash.
- Audio: streams raw PCM, optional server-side live playback, and every result
  is a WAV saved under tts_output/ with a history list; the result audio plays
  in your browser (no sounddevice needed on this machine).

Environment:
    TTS_BASE_URL     base URL of the OpenAI-compatible API
                     (default http://llama_cpp_server:8081/v1)
    UI_HOST / UI_PORT  Gradio bind address / port (default 0.0.0.0:7860)

    pip install openai httpx gradio
    # sounddevice is ONLY needed for the optional server-side live playback
"""

import base64
import json
import os
import re
import shutil
import tempfile
import threading
import time
import wave
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import httpx
from openai import (
    APIConnectionError,
    APIStatusError,
    NOT_GIVEN,
    OpenAI,
)

# In containers "localhost" is the container itself. Point this at the llama-server container,
# e.g. TTS_BASE_URL=http://llama-server:8081/v1 (compose service name) or
# http://host.docker.internal:8081/v1 (server on the host). Editable in the GUI.
BASE_URL = os.environ.get("TTS_BASE_URL", "http://llama_cpp_server:8081/v1")
MODEL_FALLBACK = "drama3"  # sent as "model"; llama-server serves a single model, the name isn't used for routing
FALLBACK_RATE = 44100  # used only if the response header carries no rate
# Runtime defaults below can be overridden by the "Advanced client settings" widgets.
PREBUFFER_SEC = 0.3  # audio to collect before live playback starts (avoids underruns)
CHUNK_BYTES = 4096  # bytes pulled per stream read

# Persistence: /workplace is the compose-mounted host dir; fall back to this file's directory.
BASE_DIR = Path("/workplace") if Path("/workplace").is_dir() else Path(__file__).resolve().parent
VOICES_JSON = BASE_DIR / "tts_voices.json"
VOICES_DIR = BASE_DIR / "tts_voices_clips"
OUT_DIR = BASE_DIR / "tts_output"

# Sampling fields we expose in the /props panel (only editable when the server reports them).
PROPS_FIELDS = ["temperature", "top_p", "top_k", "min_p", "repeat_penalty", "presence_penalty", "frequency_penalty"]
INT_PROPS = {"top_k"}  # send these back as integers
_last_props: dict = {}  # raw GET /props response, for read-modify-write on Apply

_BUSY = threading.Lock()
_STOP = threading.Event()

# ---------------------------------------------------------------------------
# HTTP / client helpers
# ---------------------------------------------------------------------------


def make_client(base_url: str) -> OpenAI:
    # trust_env=False: ignore HTTP(S)_PROXY env vars, which can hijack localhost requests
    return OpenAI(
        base_url=(base_url or "").strip().rstrip("/"),
        api_key="none",
        max_retries=0,
        http_client=httpx.Client(trust_env=False, timeout=httpx.Timeout(120, connect=5)),
    )


def _info_client() -> httpx.Client:
    return httpx.Client(trust_env=False, timeout=httpx.Timeout(10, connect=5))


def friendly_error(e: Exception, base: str) -> str:
    """Turn SDK/httpx exceptions into actionable messages."""
    if isinstance(e, APIStatusError):
        code, msg = e.status_code, getattr(e, "message", "") or str(e)
        if code == 501:
            return (
                f"HTTP 501 — {msg}. The loaded model is NOT a TTS model. Stop the server and "
                f"launch a TTS model (e.g. bash run_server/drama-3.bash or zonos-3.bash), "
                f"then press 'Check server' again. | url: {base}"
            )
        return f"HTTP {code} — {msg} | url: {base}"
    if isinstance(e, (APIConnectionError, httpx.ConnectError, httpx.TimeoutException)):
        return (
            f"Cannot reach {base} ({type(e).__name__}). Is llama-server running? "
            f"Inside the container: http://llama_cpp_server:8081/v1 · on the host: http://localhost:8081/v1"
        )
    cause = f" | cause: {e.__cause__!r}" if e.__cause__ else ""
    return f"Error: {type(e).__name__}: {e}{cause} | url: {base}"


def _rate_from_header(content_type: str | None) -> int:
    # llama-server reports e.g. "audio/pcm;rate=44100;..."
    m = re.search(r"rate=(\d+)", content_type or "")
    return int(m.group(1)) if m else FALLBACK_RATE


def ensure_speaker_tag(text: str) -> str:
    # The cloned voice is bound to the speaker tag used in the reference transcript
    # (no tag there = speaker 0), so the text must use that speaker too.
    return text if "<|speaker:" in text else f"<|speaker:0|> {text}"


def build_extra_body(ref_path: str | None, ref_text: str) -> dict:
    extra = {"stream_format": "audio"}
    if ref_path:
        extra["speaker_ref_b64"] = base64.b64encode(Path(ref_path).read_bytes()).decode()
        if ref_text and ref_text.strip():
            extra["speaker_ref_text"] = ref_text.strip()
    return extra


def split_text(text: str, max_chars: int) -> list[str]:
    """Split long text into sentence-aligned chunks of at most ~max_chars."""
    if len(text) <= max_chars:
        return [text]
    parts = [p.strip() for p in re.split(r"(?<=[.!?。！？])\s+|\n+", text) if p.strip()]
    chunks, cur = [], ""
    for p in parts:
        if cur and len(cur) + 1 + len(p) > max_chars:
            chunks.append(cur)
            cur = p
        else:
            cur = f"{cur} {p}" if cur else p
        while len(cur) > max(max_chars, 200):  # hard-split an oversized sentence
            chunks.append(cur[:max_chars])
            cur = cur[max_chars:]
    if cur:
        chunks.append(cur)
    return chunks or [text]


def _silence(ms: int, rate: int) -> bytes:
    return b"\x00" * max(0, int(rate * 2 * ms / 1000))


# ---------------------------------------------------------------------------
# Streaming synthesis
# ---------------------------------------------------------------------------


def stream_pcm(
    client: OpenAI,
    text: str,
    ref_path: str | None,
    ref_text: str,
    play: bool,
    stop: threading.Event,
    device,
    model: str,
    speed: float,
    voice: str,
    prebuffer_sec: float,
    chunk_bytes: int,
    max_bytes: int = 0,
):
    """Generator streaming one synthesis request. Yields (pcm_delta, sample_rate).

    Raw s16le mono PCM; plays live if play=True (sounddevice). Stops early when
    the stop event is set or max_bytes (0 = unlimited) is reached.
    """
    pcm, pending, leftover, out = bytearray(), bytearray(), b"", None

    extra = build_extra_body(ref_path, ref_text)
    if speed is not None and abs(float(speed) - 1.0) > 1e-6:
        extra["speed"] = float(speed)  # only sent when != 1.0 (server-dependent field)

    with client.audio.speech.with_streaming_response.create(
        model=model or MODEL_FALLBACK,
        voice=voice or NOT_GIVEN,
        input=text,
        response_format="pcm",  # raw s16le mono, no header
        extra_body=extra,
    ) as resp:
        rate = _rate_from_header(resp.headers.get("content-type"))
        yield b"", rate  # hand the rate to the caller before any audio arrives
        prebuffer = int(rate * 2 * prebuffer_sec)
        try:
            for chunk in resp.iter_bytes(chunk_bytes):
                if stop.is_set():
                    break
                data = leftover + chunk
                n = len(data) - len(data) % 2  # keep int16 frame alignment
                data, leftover = data[:n], data[n:]
                pcm += data
                if data:
                    yield bytes(data), rate
                if max_bytes and len(pcm) >= max_bytes:
                    break
                if not play:
                    continue
                if out is None:
                    pending += data
                    if len(pending) < prebuffer:
                        continue
                    out = _open_player(rate, device)
                    data, pending = bytes(pending), bytearray()
                out.write(data)  # blocks -> natural backpressure
            if play and out is None and pending and not stop.is_set():  # short clip
                out = _open_player(rate, device)
                out.write(bytes(pending))
        finally:
            if out:
                out.abort() if stop.is_set() else out.stop()  # stop() drains the buffer
                out.close()


def _open_player(rate: int, device=None):
    import sounddevice as sd  # lazy: keeps the module importable on headless boxes

    out = sd.RawOutputStream(samplerate=rate, channels=1, dtype="int16", device=device)
    out.start()
    return out


# ---------------------------------------------------------------------------
# Server info endpoints (GET /v1/models, TTS probe, GET/POST /props)
# ---------------------------------------------------------------------------


def check_server(base_url: str, model_id: str):
    """GET /v1/models -> (health markdown, model id for the request box)."""
    base_url = (base_url or "").strip().rstrip("/")
    if not base_url:
        return "⚠️ Enter the server base URL first.", model_id
    try:
        with _info_client() as c:
            r = c.get(base_url + "/models")
            r.raise_for_status()
            data = r.json().get("data") or []
        if not data:
            return f"⚠️ `{base_url}` is reachable but lists no models.", model_id
        m = data[0]
        mid = str(m.get("id", "?"))
        caps = m.get("capabilities") or []
        audio_ok = any("audio" in str(x).lower() or "tts" in str(x).lower() for x in caps)
        health = (
            f"**Server:** ✅ reachable — `{base_url}`\n\n"
            f"**Loaded model:** `{mid}`\n\n"
            f"**Capabilities:** `{caps if caps else 'not reported'}`\n\n"
            + (
                "✅ Reports audio capability — TTS should work. Press **Test TTS** to confirm."
                if audio_ok
                else "⚠️ No audio capability reported — `/v1/audio/speech` may return **501**. "
                "Press **Test TTS** to confirm; if it fails, load a TTS model "
                "(e.g. `bash run_server/drama-3.bash`)."
            )
        )
        return health, mid
    except httpx.HTTPStatusError as e:
        return f"❌ HTTP {e.response.status_code} from `{base_url}/models` — wrong base path? (expected `.../v1`)", model_id
    except Exception as e:
        return f"❌ Cannot reach `{base_url}` — {type(e).__name__}. Inside the container use `http://llama_cpp_server:8081/v1`; on the host use `http://localhost:8081/v1`.", model_id


def probe_tts(base_url: str, model_id: str) -> str:
    """Minimal /v1/audio/speech request; reports OK metrics or a diagnosis."""
    base_url = (base_url or "").strip().rstrip("/")
    if not base_url:
        return "⚠️ Enter the server base URL first."
    body = {
        "model": (model_id or MODEL_FALLBACK).strip(),
        "input": "Testing.",
        "response_format": "pcm",
        "stream_format": "audio",
    }
    t0 = time.monotonic()
    try:
        with httpx.Client(trust_env=False, timeout=httpx.Timeout(60, connect=5)) as c:
            with c.stream("POST", base_url + "/audio/speech", json=body) as r:
                if r.status_code != 200:
                    msg = ""
                    try:
                        msg = (r.json().get("error") or {}).get("message", "")
                    except Exception:
                        pass
                    if r.status_code == 501:
                        return (
                            f"❌ HTTP 501 — {msg or 'audio generation not supported'}. "
                            "The loaded model is NOT a TTS model. Stop the server and launch one "
                            "(e.g. `bash run_server/drama-3.bash` or `zonos-3.bash`), then re-check."
                        )
                    return f"❌ HTTP {r.status_code} — {msg} | url: {base_url}"
                rate = _rate_from_header(r.headers.get("content-type"))
                n = 0
                for b in r.iter_bytes(8192):
                    n += len(b) - len(b) % 2
                dt = time.monotonic() - t0
                dur = n / 2 / rate if rate else 0.0
                rtf = dt / dur if dur else 0.0
                return f"✅ TTS works — {dur:.1f}s audio @ {rate} Hz generated in {dt:.1f}s (RTF {rtf:.2f})"
    except httpx.ConnectError:
        return f"❌ Cannot reach {base_url} — is llama-server running?"
    except Exception as e:
        return f"❌ {friendly_error(e, base_url)}"


def _props_root(base: str) -> str:
    # /props lives at the server root, not under the OpenAI-compatible /v1 prefix.
    root = (base or "").strip().rstrip("/")
    return root[:-3] if root.endswith("/v1") else root


def props_load(base_url: str):
    """GET /props -> fills the runtime-settings panel. Returns 10 values."""
    global _last_props
    base_url = _props_root(base_url)
    try:
        with _info_client() as c:
            r = c.get(base_url + "/props")
            r.raise_for_status()
            d = r.json()
        _last_props = d
        dgs = d.get("default_generation_settings") or {}
        params = dgs.get("params") or {}
        info = " · ".join(
            f"**{k}:** `{d[k]}`"
            for k in ("model_path", "n_ctx", "n_gpu_layers", "n_parallel")
            if d.get(k) not in (None, "", [])
        ) or "_no model info reported_"
        vals = [str(params[f]) if f in params else "" for f in PROPS_FIELDS]
        note = (
            f"✅ Loaded {len(params)} runtime params — edit what you need and press **Apply**. "
            "Empty = keep current. Runtime only: resets when the server restarts."
        )
        missing = [f for f in PROPS_FIELDS if f not in params]
        if missing:
            note += f" (not exposed by this server: {', '.join(missing)})"
        return note, info, *vals, d
    except Exception as e:
        return f"❌ {friendly_error(e, base_url)}", "", *[""] * len(PROPS_FIELDS), {}


def props_apply(base_url: str, *vals) -> str:
    """POST /props with edited fields merged into the loaded params (read-modify-write)."""
    if not _last_props:
        return "⚠️ Press 'Load from server' first."
    base_url = _props_root(base_url)
    dgs = _last_props.get("default_generation_settings") or {}
    params = dict(dgs.get("params") or {})
    edits, warns = {}, []
    for f, v in zip(PROPS_FIELDS, vals):
        v = ("" if v is None else str(v)).strip()
        if not v:
            continue
        if f not in params:
            warns.append(f"{f} (not exposed — ignored)")
            continue
        try:
            x = float(v)
            edits[f] = int(x) if (f in INT_PROPS and x == int(x)) else x
        except ValueError:
            warns.append(f"{f}={v!r} not a number — ignored")
    if not edits:
        return "⚠️ Nothing to apply. " + ("; ".join(warns) if warns else "Fill in at least one field.")
    merged = {**dgs, "params": {**params, **edits}}
    try:
        with _info_client() as c:
            r = c.post(base_url + "/props", json={"default_generation_settings": merged})
    except Exception as e:
        return f"❌ {friendly_error(e, base_url)}"
    if r.status_code in (200, 201, 204):
        ok = ", ".join(f"{k}={v}" for k, v in edits.items())
        extra = f" — ignored: {'; '.join(warns)}" if warns else ""
        return f"✅ Applied {ok}{extra} (runtime only; resets on server restart)"
    if r.status_code == 501:
        return (
            "❌ HTTP 501 — this llama-server was started WITHOUT the `--props` flag, so its "
            "runtime settings are read-only here. Add `--props` to the server's launch line "
            "(run_server/*.bash) and restart it; reading works either way."
        )
    return f"❌ HTTP {r.status_code} — {r.text[:300]}"


# ---------------------------------------------------------------------------
# Voice library (persistent named reference clips + transcripts)
# ---------------------------------------------------------------------------


def _read_manifest() -> dict:
    try:
        return json.loads(VOICES_JSON.read_text())
    except Exception:
        return {"voices": {}}


def _write_manifest(m: dict):
    VOICES_JSON.write_text(json.dumps(m, indent=2))


def list_voices() -> list[str]:
    return sorted(_read_manifest().get("voices", {}))


def save_voice(name, clip, transcript):
    name = (name or "").strip()
    if not name:
        return "⚠️ Give the voice a name first.", gr_skip_safe()
    if not clip or not Path(clip).exists():
        return "⚠️ Upload/record a reference clip first.", gr_skip_safe()
    m = _read_manifest()
    voices = m.setdefault("voices", {})
    if name in voices:
        return f"⚠️ Voice '{name}' already exists — delete it first or pick another name.", gr_skip_safe()
    VOICES_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(clip).suffix or ".wav"
    dest = VOICES_DIR / (re.sub(r"[^A-Za-z0-9_-]+", "_", name) + "_" + uuid4().hex[:8] + ext)
    shutil.copy2(clip, dest)
    voices[name] = {
        "file": str(dest.relative_to(BASE_DIR)),
        "transcript": (transcript or "").strip(),
        "created": datetime.now().isoformat(timespec="seconds"),
    }
    _write_manifest(m)
    return f"✅ Saved voice '{name}'.", gr_update_choices(list_voices(), name)


def load_voice(name):
    v = _read_manifest().get("voices", {}).get(name or "")
    if not v:
        return gr_skip_safe(), gr_skip_safe(), "⚠️ Select a saved voice first."
    return (
        gr_audio_update(str(BASE_DIR / v["file"])),
        gr_text_update(v.get("transcript", "")),
        f"✅ Loaded '{name}' into the reference fields.",
    )


def delete_voice(name):
    m = _read_manifest()
    v = m.get("voices", {}).pop(name or "", None)
    if not v:
        return "⚠️ Select a saved voice first.", gr_skip_safe()
    try:
        (BASE_DIR / v["file"]).unlink(missing_ok=True)
    except OSError:
        pass
    _write_manifest(m)
    return f"🗑 Deleted '{name}'.", gr_update_choices(list_voices())


# gradio-agnostic update shims (gradio is only imported inside build_ui / at call time)
def gr_skip_safe():
    import gradio as gr

    return gr.skip()


def gr_update_choices(choices, value="__keep__"):
    import gradio as gr

    kw = {"choices": choices}
    if value != "__keep__":
        kw["value"] = value
    return gr.update(**kw)


def gr_audio_update(path):
    import gradio as gr

    return gr.update(value=path)


def gr_text_update(text):
    import gradio as gr

    return gr.update(value=text)


# ---------------------------------------------------------------------------
# Output history (persistent WAVs + dropdown)
# ---------------------------------------------------------------------------


def save_wav(pcm: bytes, rate: int, slug: str = "") -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", slug)[:24].strip("_")
    name = f"tts_{datetime.now():%Y%m%d_%H%M%S_%f}" + (f"_{slug}" if slug else "") + ".wav"
    try:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        path = OUT_DIR / name
    except OSError:
        path = Path(tempfile.NamedTemporaryFile(suffix=".wav", delete=False).name)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return str(path)


def list_outputs() -> list[str]:
    try:
        files = sorted(OUT_DIR.glob("tts_*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []
    return [p.name for p in files[:100]]


def select_output(name):
    return str(OUT_DIR / Path(name).name) if name else None


def delete_output(name):
    if not name:
        return "⚠️ Select a generation first.", gr_skip_safe(), gr_skip_safe()
    try:
        (OUT_DIR / Path(name).name).unlink()
        return f"🗑 Deleted {name}.", gr_update_choices(list_outputs()), gr_skip_safe()
    except OSError as e:
        return f"❌ {e}", gr_skip_safe(), gr_skip_safe()


# ---------------------------------------------------------------------------
# Server-side live playback device helpers (optional; sounddevice not always present)
# ---------------------------------------------------------------------------

DEFAULT_DEVICE = "System default"


def list_output_devices() -> list[str]:
    try:
        import sounddevice as sd

        devs = [
            f"{i}: {d['name']}"
            for i, d in enumerate(sd.query_devices())
            if d["max_output_channels"] > 0
        ]
    except Exception:
        devs = []
    return [DEFAULT_DEVICE] + devs


def _parse_device(choice: str | None):
    if not choice or choice == DEFAULT_DEVICE:
        return None
    return int(choice.split(":", 1)[0])


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------


def build_ui():
    import gradio as gr

    TAGS = ["<|speaker:0|>", "<|speaker:1|>", "(confident)", "(neutral)", "(excited)", "(whispering)"]

    def make_tag_appender(tag: str):
        def append(t):
            t = (t or "").rstrip()
            return f"{t} {tag}" if t else tag

        return append

    def stop_fn():
        _STOP.set()
        return gr.update(interactive=False)

    def speak(
        base_url, text, ref_path, ref_text, play_here, device_choice, model_id,
        auto_tag, speed, voice_param, max_secs, chunk_on, chunk_thresh, pause_ms,
        prebuffer, chunk_bytes, progress=gr.Progress(),
    ):
        base_url = (base_url or "").strip()
        text = (text or "").strip()
        if not base_url:
            yield "Enter the server base URL first.", gr.skip(), gr.skip(), gr.skip(), gr.skip()
            return
        if not text:
            yield "Enter some text first.", gr.skip(), gr.skip(), gr.skip(), gr.skip()
            return
        if not _BUSY.acquire(blocking=False):
            yield "Already generating — press Stop first.", gr.skip(), gr.skip(), gr.skip(), gr.skip()
            return
        _STOP.clear()
        client = make_client(base_url)
        note, status, result_path = "", None, None
        last_yield = 0.0
        try:
            if play_here:
                try:
                    import sounddevice as sd  # fails if the package/PortAudio is missing

                    sd.query_devices(kind="output")  # fails with "device -1" if no sound card
                except Exception:
                    play_here = False
                    note += " (live playback unavailable here: no audio device; use the browser player)"
            if ref_path and not (ref_text or "").strip():
                note += " (no transcript given: cloning quality will suffer)"

            chunks = split_text(text, int(chunk_thresh)) if chunk_on else [text]
            total, rate = bytearray(), None
            t0 = time.monotonic()
            for ci, chunk in enumerate(chunks):
                if _STOP.is_set():
                    break
                inp = ensure_speaker_tag(chunk) if auto_tag else chunk
                max_bytes = 0
                if max_secs and rate:
                    max_bytes = max(0, int(max_secs * rate * 2) - len(total))
                    if max_bytes == 0:
                        break
                for delta, r in stream_pcm(
                    client, inp, ref_path, ref_text, play_here, _STOP,
                    _parse_device(device_choice), model_id, speed, voice_param,
                    prebuffer, chunk_bytes, max_bytes,
                ):
                    rate = r
                    total += delta
                    now = time.monotonic()
                    if now - last_yield > 0.4:  # rate-limit UI updates
                        last_yield = now
                        secs = len(total) / 2 / (rate or FALLBACK_RATE)
                        yield f"[chunk {ci + 1}/{len(chunks)}] generating… {secs:.1f}s audio{note}", gr.skip(), gr.skip(), gr.skip(), gr.skip()
                        frac = min(1.0, secs / max_secs) if max_secs else None
                        try:
                            progress(frac, desc=f"[chunk {ci + 1}/{len(chunks)}] {secs:.1f}s audio")
                        except Exception:
                            pass
                if pause_ms and ci < len(chunks) - 1 and not _STOP.is_set() and rate:
                    total += _silence(int(pause_ms), rate)
                if max_secs and rate and len(total) / 2 / rate >= max_secs:
                    break

            if not total:
                status = "Server returned no audio."
            else:
                tag = " (stopped)" if _STOP.is_set() else ""
                secs = len(total) / 2 / rate
                dt = time.monotonic() - t0
                rtf = f", RTF {dt / secs:.2f}" if secs else ""
                status = f"Done{tag}: {secs:.1f}s @ {rate} Hz in {dt:.1f}s{rtf} · {len(chunks)} chunk(s){note}"
                result_path = save_wav(bytes(total), rate, slug=text[:24])
        except Exception as e:
            status = friendly_error(e, base_url)
        finally:
            _BUSY.release()
        yield status, result_path, gr.update(interactive=True), gr.update(interactive=False), gr.update(choices=list_outputs())

    with gr.Blocks(title="llama.cpp TTS") as demo:
        gr.Markdown(
            "## llama.cpp TTS client\n"
            "Stream speech from any llama-server TTS model. Workflow: stop the LLM server, "
            "launch a TTS model (`run_server/drama-3.bash` / `zonos-3.bash`), then **Check server** → **Test TTS** → **Speak**."
        )

        # ---------------- Connection ----------------
        with gr.Accordion("Connection", open=True):
            base_url = gr.Textbox(
                label="Server base URL",
                value=BASE_URL,
                placeholder="http://llama_cpp_server:8081/v1 (container) or http://localhost:8081/v1 (host)",
            )
            model_id = gr.Textbox(
                label="Model name sent with requests",
                value=MODEL_FALLBACK,
                placeholder="auto-filled by Check server (llama-server ignores it — it serves whatever is loaded)",
            )
            with gr.Row():
                check_btn = gr.Button("Check server", variant="primary")
                test_btn = gr.Button("Test TTS")
            health_md = gr.Markdown("Not checked yet — runs automatically on page load, or press **Check server**.")
            test_note = gr.Textbox(label="TTS probe", interactive=False, value="Press **Test TTS** after loading a model to confirm speech works.")

        # ---------------- Settings ----------------
        with gr.Accordion("Settings", open=False):
            gr.Markdown("### Synthesis")
            auto_tag = gr.Checkbox(
                label="Auto-insert <|speaker:0|> when the text has no speaker tag (Drama-3 style)", value=True
            )
            speed = gr.Slider(label="Speed (sent only when ≠ 1.0; server-dependent)", minimum=0.5, maximum=2.0, value=1.0, step=0.05)
            voice_param = gr.Textbox(label="Voice override (leave empty unless your server demands one)", placeholder="empty = not sent")
            max_secs = gr.Slider(label="Max output seconds (0 = off; client-side guard against runaway generation)", minimum=0, maximum=300, value=0, step=10)
            chunk_on = gr.Checkbox(label="Split long text into chunks", value=True)
            chunk_thresh = gr.Slider(label="Chunk threshold (characters)", minimum=200, maximum=5000, value=1200, step=100)
            pause_ms = gr.Slider(label="Pause between chunks (ms)", minimum=0, maximum=2000, value=300, step=50)

            gr.Markdown("### Voice cloning & library")
            ref_audio = gr.Audio(
                label="Reference clip (wav; the server uses at most ~30 s)",
                type="filepath",
                sources=["upload", "microphone"],
            )
            ref_text = gr.Textbox(
                label="Reference transcript (exactly what the clip says)",
                lines=2,
                placeholder="<|speaker:0|> optional tag; no tag = speaker 0",
            )
            with gr.Row():
                voice_dd = gr.Dropdown(label="Saved voices", choices=list_voices(), value=None, scale=2)
                voice_name = gr.Textbox(label="Name for saving the current clip", scale=2)
            with gr.Row():
                v_save = gr.Button("Save current as…", scale=1)
                v_load = gr.Button("Load", scale=1)
                v_del = gr.Button("Delete", scale=1)
                v_ref = gr.Button("Refresh list", scale=1)
            lib_note = gr.Textbox(label="Library status", interactive=False)

            gr.Markdown(
                "### Server runtime settings (/props)\n"
                "The same knobs the llama-server web UI edits. **Runtime only — resets when the server restarts.** "
                "Model choice and launch flags (`--tts-lang`, `--tts-voice`, context size…) still live in `run_server/*.bash`.\n\n"
                "Reading works always; **applying** needs the server started with `--props` "
                "(not present in the current run_server scripts — add the flag there to enable it)."
            )
            with gr.Row():
                props_load_btn = gr.Button("Load from server")
                props_apply_btn = gr.Button("Apply edits", variant="primary")
            props_note = gr.Textbox(label="Status", interactive=False)
            props_info = gr.Markdown("")
            prop_boxes = []
            with gr.Row():
                for f in ("temperature", "top_p", "top_k"):
                    prop_boxes.append(gr.Textbox(label=f, scale=1))
            with gr.Row():
                for f in ("min_p", "repeat_penalty", "presence_penalty", "frequency_penalty"):
                    prop_boxes.append(gr.Textbox(label=f, scale=1))
            props_raw = gr.JSON(label="Raw /props response (read-only)", value={})

            gr.Markdown("### Advanced client settings")
            play_here = gr.Checkbox(
                label="Play live on the machine running this GUI (server-side audio; needs sounddevice + a sound card there)",
                value=True,
            )
            with gr.Row():
                device = gr.Dropdown(
                    choices=list_output_devices(),
                    value=DEFAULT_DEVICE,
                    label="Output device (live playback)",
                    scale=4,
                )
                refresh = gr.Button("Refresh devices", scale=1)
            prebuffer = gr.Slider(label="Playback prebuffer (s)", minimum=0.0, maximum=2.0, value=PREBUFFER_SEC, step=0.05)
            chunk_bytes = gr.Slider(label="Stream read size (bytes)", minimum=1024, maximum=65536, value=CHUNK_BYTES, step=1024)

        # ---------------- Main ----------------
        text = gr.Textbox(
            label="Text",
            lines=4,
            value="<|speaker:0|> (confident) Testing live streaming from llama-server.",
        )
        gr.Markdown("_Style/speaker tags are model-dependent — check the model card. Click to append:_")
        tag_btns = []
        with gr.Row():
            for tag in TAGS:
                tag_btns.append(gr.Button(tag, variant="secondary"))
        with gr.Row():
            go = gr.Button("Speak", variant="primary")
            stop = gr.Button("Stop", interactive=False)
        status = gr.Textbox(label="Status", interactive=False)
        result = gr.Audio(label="Last output (plays in your browser)", type="filepath")
        with gr.Row():
            history_dd = gr.Dropdown(label="Saved generations (tts_output/)", choices=list_outputs(), value=None, scale=4)
            h_del = gr.Button("Delete selected", scale=1)
        history_note = gr.Textbox(label="History status", interactive=False)

        # ---------------- Wiring ----------------
        speak_inputs = [
            base_url, text, ref_audio, ref_text, play_here, device, model_id,
            auto_tag, speed, voice_param, max_secs, chunk_on, chunk_thresh,
            pause_ms, prebuffer, chunk_bytes,
        ]
        speak_outputs = [status, result, go, stop, history_dd]
        go.click(speak, speak_inputs, speak_outputs)
        text.submit(speak, speak_inputs, speak_outputs)
        stop.click(stop_fn, None, [stop])

        check_btn.click(check_server, [base_url, model_id], [health_md, model_id])
        demo.load(check_server, [base_url, model_id], [health_md, model_id])
        test_btn.click(probe_tts, [base_url, model_id], [test_note])

        for tag, btn in zip(TAGS, tag_btns):
            btn.click(make_tag_appender(tag), text, text)

        props_load_btn.click(
            props_load, [base_url], [props_note, props_info, *prop_boxes, props_raw]
        )
        props_apply_btn.click(props_apply, [base_url, *prop_boxes], [props_note])

        v_save.click(save_voice, [voice_name, ref_audio, ref_text], [lib_note, voice_dd])
        v_load.click(load_voice, [voice_dd], [ref_audio, ref_text, lib_note])
        v_del.click(delete_voice, [voice_dd], [lib_note, voice_dd])
        v_ref.click(lambda: gr.update(choices=list_voices()), None, voice_dd)

        refresh.click(lambda: gr.update(choices=list_output_devices()), None, device)
        history_dd.select(select_output, history_dd, [result])
        h_del.click(delete_output, history_dd, [history_note, history_dd, result])

    return demo


if __name__ == "__main__":
    # Inside a container use UI_HOST=0.0.0.0 and publish the port (-p 7861:7861).
    build_ui().launch(
        server_name=os.environ.get("UI_HOST", "0.0.0.0"),
        server_port=int(os.environ.get("UI_PORT", "7860")),
    )