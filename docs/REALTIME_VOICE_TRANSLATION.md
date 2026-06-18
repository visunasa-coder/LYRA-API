# LYRA Real-Time Voice Translation

This flow records short browser microphone chunks, sends them to the FastAPI
backend, transcribes locally with faster-whisper when configured, translates the
detected text into each selected listener language, and stores the meeting
timeline.

## Install

Install the backend dependencies first:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Install the optional local speech model provider:

```powershell
.\.venv\Scripts\python.exe -m pip install faster-whisper
```

## Speech Settings

The STT provider is lazy-loaded, so the API can start even when faster-whisper or
the model files are unavailable. Configure it with:

```powershell
$env:LYRA_WHISPER_MODEL = "base"
$env:LYRA_WHISPER_DEVICE = "cpu"
$env:LYRA_WHISPER_COMPUTE_TYPE = "int8"
```

Defaults:

```text
LYRA_WHISPER_MODEL=base
LYRA_WHISPER_DEVICE=cpu
LYRA_WHISPER_COMPUTE_TYPE=int8
```

## Run Backend

```powershell
.\.venv\Scripts\python.exe -m uvicorn lyra_api.main:app --reload --host 127.0.0.1 --port 8000
```

If authentication is enabled, create an API key with `chat:write` scope and paste
it into the UI API key field.

## Open Frontend

Serve the repo folder from an allowed local origin:

```powershell
.\.venv\Scripts\python.exe -m http.server 3000
```

Open:

```text
http://127.0.0.1:3000/translate-live-v2.html
```

In the page, set:

```text
LYRA API: http://127.0.0.1:8000
Meeting ID: any stable meeting id
Speaker: current speaker name
Listener languages: every target language to fan out to
```

Use `Start Mic Translation` for server-side STT. The older `Start Live` button
uses browser speech recognition and remains available for browsers that support
it.

## API

HTTP audio chunks:

```text
POST /translate/meeting/audio
multipart/form-data:
  audio: webm/wav chunk
  meeting_id: demo-meeting-1
  speaker: Vishal
  source_lang: auto
  target_langs: English,Hindi,Tamil
```

`target_langs` can also be a JSON list:

```json
["English", "Hindi", "Tamil"]
```

WebSocket scaffold:

```text
WS /translate/meeting/ws
```

Send a config JSON message first, then binary audio chunks:

```json
{
  "type": "config",
  "meeting_id": "demo-meeting-1",
  "speaker": "Vishal",
  "source_lang": "auto",
  "target_langs": ["English", "Hindi", "Tamil"]
}
```

## Troubleshooting

Microphone permission:
Use Chrome or Edge on `localhost`, `127.0.0.1`, or HTTPS. If permission is
blocked, reset the site permission in the browser address bar and click
`Start Mic Translation` again.

Speech model unavailable:
The API returns `Speech model is not configured` when faster-whisper is missing
or the configured model cannot be loaded. Install `faster-whisper`, check the
`LYRA_WHISPER_*` values, and make sure the model is available locally or can be
downloaded.

FFmpeg or audio decoding:
Browser chunks are usually `audio/webm` with Opus. If transcription fails with
audio decode errors, install FFmpeg and ensure it is on `PATH`, or switch the
browser/recorder to a supported format such as WAV.

Gemini/API quota busy:
If a translation provider is rate-limited or busy, the backend falls back where
possible and records the provider error on the transcript event. The UI shows
`Translation provider busy` for quota, rate-limit, and busy errors.

Empty speech or silence:
Chunks with no detected text return an empty `detected_text` and no translations.
The UI skips those chunks and does not append duplicate empty transcript rows.
