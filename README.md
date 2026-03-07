# Real-Time Translation System

Windows desktop app for turning live English speech into readable Chinese subtitles.

It captures microphone or system audio, segments speech with Silero VAD, transcribes with faster-whisper, translates with Google / Argos / optional OpenAI, and displays the result in a floating bilingual overlay. The current version is tuned for real video playback with pause-aware segmentation, short-fragment merging, subtitle polishing, and automatic Windows CUDA runtime wiring for GPU Whisper.

## Features

- Microphone input or Windows WASAPI loopback capture
- Built-in audio self-check and default loopback device selection
- Real-time STT with partial + final events
- Readable subtitle segmentation
  - pause-aware cuts
  - dangling-fragment hold + merge
  - filler cleanup and Chinese punctuation polishing
- Three latency profiles: `low_latency`, `balanced`, `high_quality`
- Three VAD modes
  - `strict`: Silero-only
  - `hybrid`: Silero + energy fallback
  - `disabled`: bypass VAD, fixed segmentation
- faster-whisper with Windows GPU runtime auto-registration and CPU fallback
- Translation engines: Google, Argos, optional OpenAI
- Floating subtitle overlay and bilingual control panel
- Runtime metrics for signal, latency, engine, and segmentation quality

## Installation

```bash
git clone https://github.com/Hypnos-fun/real-time-translation-system.git
cd real-time-translation-system
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

On Windows, `pip install -r requirements.txt` also installs the CUDA runtime wheels needed by `faster-whisper` / `ctranslate2`, so GPU inference can work without a full CUDA Toolkit install.

## Requirements

- Python 3.10+
- Windows 10/11 recommended for loopback capture (WASAPI via `pyaudiowpatch`)
- NVIDIA GPU is optional but recommended for lower latency and stronger default models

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

If OpenAI is unavailable, the app falls back to Google / Argos automatically.

## Latency / Segmentation Tips

- `low_latency`: fastest reaction, shorter segments, best when GPU is available
- `balanced`: safer default when audio is noisy or speakers pause less clearly
- `high_quality`: slower but more stable segmentation and larger decode budget

If subtitles are too fragmented:
- try `balanced` or `high_quality`
- try `hybrid` VAD mode
- use audio self-check in UI and verify input signal level

If you want lower delay:
- keep `low_latency`
- use `tiny.en`

If you want better readability:
- use `base.en` or `small.en` on GPU
- prefer `hybrid` VAD mode
- switch translation engine to `argos` when online translation is unstable

## License

MIT
