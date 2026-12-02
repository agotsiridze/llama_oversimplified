"""Drama 3 TTS client for llama-server, using the OpenAI SDK.

- Streams raw PCM from /v1/audio/speech and plays it as it arrives (sounddevice).
- Optional voice cloning: reference clip (base64) + its transcript.
- Reads the real sample rate from the response Content-Type instead of guessing.

    pip install openai sounddevice gradio
"""

import base64
import os
import re
import tempfile
import threading
import wave
from pathlib import Path

import httpx
from openai import NOT_GIVEN, OpenAI

# In containers "localhost" is the container itself. Point this at the llama-server container,
# e.g. TTS_BASE_URL=http://llama-server:8081/v1 (compose service name) or
# http://host.docker.internal:8081/v1 (server on the host).
BASE_URL = os.environ.get("TTS_BASE_URL", "http://llama_cpp_server:8081/v1")
MODEL = "drama3"  # llama-server serves a single model; the name isn't used for routing
VOICE = NOT_GIVEN  # Drama 3 has no preset voices. Set a string only if your server demands one.
FALLBACK_RATE = 44100  # Drama 3 outputs 44.1 kHz; used only if the header has no rate
PREBUFFER_SEC = 0.3  # audio to collect before playback starts (avoids underruns)

# trust_env=False: ignore HTTP(S)_PROXY env vars, which can hijack localhost requests
client = OpenAI(
    base_url=BASE_URL,
    api_key="none",
    max_retries=0,
    http_client=httpx.Client(trust_env=False, timeout=httpx.Timeout(120, connect=5)),
)

_busy = threading.Lock()
_stop = threading.Event()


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
        extra["speaker_ref_b64"] = base64.b64encode(
            Path(ref_path).read_bytes()
        ).decode()
        if ref_text and ref_text.strip():
            extra["speaker_ref_text"] = ref_text.strip()
    return extra


def _open_player(rate: int, device=None):
    import sounddevice as sd  # lazy: keeps the module importable on headless boxes

    out = sd.RawOutputStream(samplerate=rate, channels=1, dtype="int16", device=device)
    out.start()
    return out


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


def synthesize(text, ref_path=None, ref_text="", play=True, stop=None, device=None):
    """Stream TTS. Returns (pcm_s16le_bytes, sample_rate). Plays live if play=True."""
    stop = stop or threading.Event()
    pcm, pending, leftover, out = bytearray(), bytearray(), b"", None

    with client.audio.speech.with_streaming_response.create(
        model=MODEL,
        voice=VOICE,
        input=ensure_speaker_tag(text),
        response_format="pcm",  # raw s16le mono, no header
        extra_body=build_extra_body(ref_path, ref_text),
    ) as resp:
        rate = _rate_from_header(resp.headers.get("content-type"))
        prebuffer = int(rate * 2 * PREBUFFER_SEC)
        try:
            for chunk in resp.iter_bytes(4096):
                if stop.is_set():
                    break
                data = leftover + chunk
                n = len(data) - len(data) % 2  # keep int16 frame alignment
                data, leftover = data[:n], data[n:]
                pcm += data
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
    return bytes(pcm), rate


def save_wav(pcm: bytes, rate: int) -> str:
    path = tempfile.NamedTemporaryFile(suffix=".wav", delete=False).name
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return path


def build_ui():
    import gradio as gr

    def speak(text, ref_path, ref_text, play_here, device_choice):
        text = (text or "").strip()
        if not text:
            yield "Enter some text first.", None
            return
        if not _busy.acquire(blocking=False):
            yield "Already generating. Press Stop first.", None
            return
        _stop.clear()
        try:
            note = ""
            if play_here:
                try:
                    import sounddevice as sd  # fails if the package/PortAudio is missing

                    sd.query_devices(
                        kind="output"
                    )  # fails with "device -1" if no sound card
                except Exception:
                    play_here = False
                    note += " (live playback unavailable here: no audio output device; use the player below)"
            if ref_path and not (ref_text or "").strip():
                note += " (no transcript given: cloning quality will suffer)"
            yield "Generating..." + note, None
            pcm, rate = synthesize(
                text,
                ref_path,
                ref_text,
                play=play_here,
                stop=_stop,
                device=_parse_device(device_choice),
            )
            if not pcm:
                yield "Server returned no audio.", None
                return
            tag = " (stopped)" if _stop.is_set() else ""
            yield f"Done{tag}: {len(pcm) / 2 / rate:.1f}s @ {rate} Hz{note}", save_wav(
                pcm, rate
            )
        except Exception as e:
            cause = f" | cause: {e.__cause__!r}" if e.__cause__ else ""
            yield f"Error: {e}{cause} | url: {BASE_URL}", None
        finally:
            _busy.release()

    with gr.Blocks(title="Drama 3 TTS") as demo:
        gr.Markdown("## Drama 3 TTS client")
        text = gr.Textbox(
            label="Text",
            lines=4,
            value="<|speaker:0|> (confident) Testing live streaming from llama-server.",
        )
        with gr.Accordion("Voice cloning (optional)", open=False):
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
        play_here = gr.Checkbox(
            label="Play live on this machine while generating", value=True
        )
        with gr.Row():
            device = gr.Dropdown(
                choices=list_output_devices(),
                value=DEFAULT_DEVICE,
                label="Output device (live playback)",
                scale=4,
            )
            refresh = gr.Button("Refresh devices", scale=1)
        refresh.click(lambda: gr.update(choices=list_output_devices()), None, device)
        with gr.Row():
            go = gr.Button("Speak", variant="primary")
            stop = gr.Button("Stop")
        status = gr.Textbox(label="Status", interactive=False)
        result = gr.Audio(label="Last output", type="filepath")

        inputs = [text, ref_audio, ref_text, play_here, device]
        go.click(speak, inputs, [status, result])
        text.submit(speak, inputs, [status, result])
        stop.click(lambda: _stop.set())
    return demo


if __name__ == "__main__":
    # Inside a container use UI_HOST=0.0.0.0 and publish the port (-p 7861:7861).
    build_ui().launch(
        server_name=os.environ.get("UI_HOST", "0.0.0.0"),
        server_port=int(os.environ.get("UI_PORT", "7860")),
    )
