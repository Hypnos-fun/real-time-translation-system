<p align="center">
  <img src="assets/logo_transparent.png" alt="Real-Time Translation System" width="120">
</p>

<h1 align="center">🎙️ Real-Time Translation System</h1>

<p align="center">
  <b>Listen. Transcribe. Translate. — All in Real Time.</b><br>
  <sub>Powered by Whisper AI · Silero VAD · Google / Argos Translate</sub>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10%2B-blue?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Whisper-AI%20STT-orange?style=flat-square&logo=openai&logoColor=white" alt="Whisper AI">
  <img src="https://img.shields.io/badge/PySide6-Qt%20GUI-green?style=flat-square&logo=qt&logoColor=white" alt="PySide6">
  <img src="https://img.shields.io/badge/license-MIT-purple?style=flat-square" alt="MIT License">
</p>

---

## ✨ What is this?

A **desktop application** that captures audio from your microphone or system output (loopback) in real time, transcribes speech using **OpenAI Whisper**, and translates it instantly into your target language — with live subtitles displayed as a translucent overlay on your screen.

> 🎮 Perfect for: watching foreign streams, attending international meetings, learning languages, or following along with untranslated media.

---

## 🚀 Key Features

| Feature | Description |
|---|---|
| 🎤 **Real-Time STT** | Whisper-powered speech-to-text with multiple model sizes (tiny → large-v3) |
| 🔊 **System Audio Capture** | Capture speaker/loopback audio — no mic needed |
| 🌍 **Multi-Language** | Supports 8+ source languages and 10+ target languages |
| 🔄 **Dual Translation Engine** | Switch between Google Translate (online) and Argos Translate (offline) |
| 🖥️ **Subtitle Overlay** | Always-on-top translucent subtitle window — works over any app |
| 🎨 **Glassmorphism UI** | Modern dark theme with gradient accents and smooth interactions |
| 🌐 **Bilingual Interface** | Full English / 中文 UI with one-click switch |
| ⚡ **Threaded Pipeline** | Audio → VAD → Whisper → Translation runs on parallel worker threads |

---

## 🏗️ Architecture

```
┌─────────────┐     Queue     ┌──────────────┐     Queue     ┌──────────────┐
│ AudioCapture │ ───────────→ │  VAD+Whisper  │ ───────────→ │  Translator  │
│    Thread    │              │    Thread     │              │    Thread    │
└─────────────┘               └──────────────┘               └──────────────┘
                                                                     │
                                                              Signal │
                                                                     ▼
                                                          ┌──────────────────┐
                                                          │  Subtitle Overlay │
                                                          │   (Qt Widget)     │
                                                          └──────────────────┘
```

---

## 📦 Installation

```bash
# 1. Clone the repository
git clone https://github.com/Hypnos-fun/real-time-translation-system.git
cd real-time-translation-system

# 2. Create a virtual environment
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # macOS / Linux

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run
python main.py
```

> **Note:** First run will download the Whisper model (~150 MB for `base`). Larger models require more VRAM.

---

## 🔧 Supported Languages

**Source (Speech Recognition):**
English · 中文 · 日本語 · 한국어 · Français · Español · Deutsch · Русский · Auto-Detect

**Target (Translation):**
中文 · English · 日本語 · 한국어 · Français · Español · Deutsch · Русский · Português · العربية

---

## 🛠️ Tech Stack

- **STT Engine:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (CTranslate2 backend)
- **VAD:** Silero Voice Activity Detection via ONNX Runtime
- **Translation:** [deep-translator](https://github.com/nidhaloff/deep-translator) (Google) + [Argos Translate](https://github.com/argosopentech/argos-translate) (Offline)
- **GUI:** PySide6 (Qt 6) with custom glassmorphism stylesheet
- **Audio:** sounddevice + NumPy for real-time audio streaming

---

## 📄 License

MIT License — feel free to use, modify, and distribute.

---

<p align="center">
  <sub>Built with ❤️ and Whisper AI</sub>
</p>
