# Real-Time Translation System

Desktop app for real-time speech transcription and translation:
- Capture microphone or Windows loopback audio
- Segment speech with Silero VAD (strict/hybrid) or fixed chunk mode
- Transcribe with faster-whisper
- Translate with Google / Argos / optional OpenAI
- Display subtitles in a floating overlay

## Features

- Real-time STT with partial + final events
- Three latency profiles (`low_latency`, `balanced`, `high_quality`)
- Three VAD modes
  - `strict`: Silero-only
  - `hybrid`: Silero + energy fallback
  - `disabled`: bypass VAD, fixed segmentation
- Context-window translation and fallback chain
- Bilingual UI (English / 中文)
- Runtime metrics for signal and segmentation quality

## Installation

```bash
git clone https://github.com/Hypnos-fun/real-time-translation-system.git
cd real-time-translation-system
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## Requirements

- Python 3.10+
- Windows recommended for loopback capture (WASAPI via `pyaudiowpatch`)

## Optional OpenAI Translator

1. Install dependencies:
```bash
pip install -r requirements.txt
```
2. In `config.py`:
```python
OPENAI_ENABLED = True
OPENAI_MODEL = "gpt-4.1-mini"
```
3. Set API key:
```powershell
$env:OPENAI_API_KEY="your_key_here"
```

If OpenAI is unavailable, the app falls back to Google/Argos automatically.

## Latency / Segmentation Tips

- `low_latency`: fastest reaction, more aggressive cuts
- `balanced`: default for most devices
- `high_quality`: slower but more stable segmentation

If subtitles are too fragmented:
- try `balanced` or `high_quality`
- try `hybrid` VAD mode
- use audio self-check in UI and verify input signal level

## License

MIT
