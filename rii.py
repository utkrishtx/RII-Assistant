import json
import os
import re
import asyncio
import subprocess
import tempfile
import urllib.parse
import pyttsx3
import webbrowser
import datetime
import requests
import pyautogui
import numpy as np
import sounddevice as sd
import speech_recognition as sr
from pathlib import Path
from send2trash import send2trash
from google import genai
from google.genai import types

# ---------- Settings ----------
MODEL = "gemini-3.5-flash-lite"   # 404 aaye to AI Studio se current free model ka naam copy karo
WHISPER_SIZE = "small"            # slow laptop pe "base"
VOICE = "en-IN-NeerjaNeural"      # natural Indian voice
USE_EDGE_TTS = True               # False karo to robot awaaz
SAMPLE_RATE = 16000
MEMORY_FILE = "memory.json"
NOTES_FILE = "notes.txt"

WAKE_MODE = True                  # True = "Hey Dudu" bolke jagao, False = Enter/type wala tareeka
WAKE_CHUNK_SECONDS = 4            # wake word ke liye kitni der ke tukde sunna hai
SILENCE_LEVEL = 0.01              # Wake na ho to 0.005 karo, bina wajah jaage to 0.02
DEBUG_LEVEL = False               # True karo to mic ka volume print hoga
MAX_COMMAND_SECONDS = 20          # command bolne ka maximum time
END_SILENCE_SECONDS = 1.5         # itni der chup rahoge to sunna band (beech mein kate to 2.0 karo)
CONVERSATION_TIMEOUT = 10         # itne second kuch na bolo to Dudu wapas so jata hai

# "Hey Dudu". Whisper kuch aur likhe to variants yahan jod do (terminal mein (heard): dekho)
WAKE_REGEX = re.compile(
    r"\b(hey|hi|hay|ok|okay)\W*(dudu|du\W*du|doodoo|doo\W*doo|dodo|do\W*do|dudo|dodu)\b"
)

# Bolne ke liye sound-spelling (screen pe asli naam hi dikhega)
PRONUNCIATION = {
    "DUDU": "Doodoo",
    "Utkrisht": "Utkrisht",
}

SYSTEM = (
    "You are Dudu, a smart and friendly personal assistant. Reply in simple, clear English "
    "in 2-3 short sentences. No markdown, stars or emoji. "
    "Use the right tool whenever the user asks you to do something on the computer "
    "(open or close apps, open websites, search, play YouTube, change volume, take screenshot, "
    "weather, notes, time, delete files). If you do not know something, say so; do not guess. "
    "When the user shares a lasting fact about themselves (name, role, preferences, goals), "
    "call remember_fact. You do have permanent memory; never say you do not. "
    "To delete a file, call delete_file with the full path; the program itself asks the user to confirm."
)

# ---------- Setup ----------
client = genai.Client()  # GEMINI_API_KEY environment se leta hai
engine = pyttsx3.init()
recognizer = sr.Recognizer()
history = []

try:
    from faster_whisper import WhisperModel
    stt_model = WhisperModel(WHISPER_SIZE, compute_type="int8")
    USE_WHISPER = True
except Exception as e:
    print("Whisper not found, using Google recognizer.", e)
    USE_WHISPER = False

# ---------- Memory ----------
def load_memory():
    if os.path.exists(MEMORY_FILE):
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def save_memory(facts):
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump(facts, f, ensure_ascii=False, indent=2)

memory = load_memory()

# ---------- Voice output ----------
def clean_for_speech(text):
    text = re.sub(r"[*_#`]", "", text)
    for word, sound in PRONUNCIATION.items():
        text = re.sub(rf"\b{re.escape(word)}\b", sound, text, flags=re.IGNORECASE)
    return text

def speak_edge(text):
    import edge_tts
    path = os.path.join(tempfile.gettempdir(), "dudu_voice.mp3")
    asyncio.run(edge_tts.Communicate(text, VOICE).save(path))
    ps = (
        "Add-Type -AssemblyName presentationCore;"
        "$p = New-Object System.Windows.Media.MediaPlayer;"
        f"$p.Open([uri]'{path}'); $p.Play();"
        "while(-not $p.NaturalDuration.HasTimeSpan){Start-Sleep -Milliseconds 100};"
        "Start-Sleep -Seconds ([math]::Ceiling($p.NaturalDuration.TimeSpan.TotalSeconds) + 1)"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)

def speak(text):
    print("Dudu:", text)
    text = clean_for_speech(text)
    if USE_EDGE_TTS:
        try:
            speak_edge(text)
            return
        except Exception as e:
            print("(Natural voice failed, using robot voice)", e)
    engine.say(text)
    engine.runAndWait()

# ---------- Tools (Gemini inhe khud call karta hai) ----------
APPS = {
    "notepad": "notepad", "calculator": "calc", "paint": "mspaint",
    "chrome": "chrome", "vscode": "code", "explorer": "explorer",
}

CLOSE_NAMES = {
    "chrome": "chrome.exe", "google": "chrome.exe", "browser": "chrome.exe",
    "edge": "msedge.exe", "firefox": "firefox.exe",
    "notepad": "notepad.exe", "calculator": "CalculatorApp.exe",
    "paint": "mspaint.exe", "vscode": "Code.exe",
}

def open_website(name: str) -> str:
    """Open a website in the browser. name can be youtube, google, github, instagram or any site name."""
    name = re.sub(r"[^a-z0-9]", "", name.lower())
    if not name:
        return "Invalid website name"
    sites = {"github": "https://github.com/utkrishtx"}
    url = sites.get(name, f"https://{name}.com")
    webbrowser.open(url)
    return f"Opened {name}"

def get_time() -> str:
    """Get the current local date and time."""
    return datetime.datetime.now().strftime("%A, %d %B %Y, %I:%M %p")

def remember_fact(fact: str) -> str:
    """Save an important lasting fact about the user (name, role, preferences, goals) to permanent memory."""
    if fact.lower() not in [m.lower() for m in memory]:
        memory.append(fact)
        save_memory(memory)
    return "Saved"

def open_app(name: str) -> str:
    """Open a desktop app. name can be notepad, calculator, paint, chrome, vscode, explorer."""
    cmd = APPS.get(name.lower().strip())
    if not cmd:
        return f"I don't know the app {name}. Known apps: {', '.join(APPS)}"
    subprocess.Popen(f"start {cmd}", shell=True)
    return f"Opened {name}"

def close_app(name: str) -> str:
    """Close a running desktop app or browser. name can be chrome, google, browser, edge, firefox, notepad, calculator, paint."""
    exe = CLOSE_NAMES.get(name.lower().strip())
    if not exe:
        return f"I can only close: {', '.join(CLOSE_NAMES)}"
    if exe == "Code.exe":
        return "Blocked: I will not close VS Code because I am running inside it."
    result = subprocess.run(["taskkill", "/IM", exe, "/F"], capture_output=True, text=True)
    if result.returncode == 0:
        return f"Closed {name}"
    return f"{name} is not running"

def search_web(query: str) -> str:
    """Search Google for something in the browser."""
    webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(query))
    return f"Searched for {query}"

def play_youtube(query: str) -> str:
    """Search YouTube for a song or video and open the results."""
    webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query))
    return f"Opened YouTube results for {query}"

def set_volume(action: str) -> str:
    """Change system volume. action must be 'up', 'down' or 'mute'."""
    key = {"up": "volumeup", "down": "volumedown", "mute": "volumemute"}.get(action.lower())
    if not key:
        return "Action must be up, down or mute"
    for _ in range(1 if key == "volumemute" else 5):
        pyautogui.press(key)
    return f"Volume {action}"

def take_screenshot() -> str:
    """Take a screenshot and save it in the project folder."""
    name = datetime.datetime.now().strftime("screenshot_%Y%m%d_%H%M%S.png")
    pyautogui.screenshot(name)
    return f"Screenshot saved as {name}"

def get_weather(city: str) -> str:
    """Get current weather for a city."""
    try:
        r = requests.get(f"https://wttr.in/{urllib.parse.quote(city)}?format=3", timeout=8)
        return r.text.strip()
    except Exception:
        return "Could not fetch weather right now"

def add_note(text: str) -> str:
    """Save a note for the user to a notes file."""
    with open(NOTES_FILE, "a", encoding="utf-8") as f:
        f.write(datetime.datetime.now().strftime("[%d %b %I:%M %p] ") + text + "\n")
    return "Note saved"

def read_notes() -> str:
    """Read all saved notes."""
    if not os.path.exists(NOTES_FILE):
        return "No notes yet"
    with open(NOTES_FILE, "r", encoding="utf-8") as f:
        return f.read()[-1500:]

def delete_file(path: str) -> str:
    """Delete a file or folder after the user confirms in the terminal. It goes to the Recycle Bin."""
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = Path.cwd() / p
    p = p.resolve()
    home = Path.home().resolve()

    if home not in p.parents:
        return "Blocked: I can only delete things inside your user folder."
    if p.parent == home:
        return "Blocked: I will not delete top-level folders like Documents or Desktop."
    if p == Path(__file__).resolve():
        return "Blocked: I will not delete my own code."
    if not p.exists():
        return f"Not found: {p}"

    speak(f"Do you want me to delete {p.name}? Type YES in the terminal to confirm.")
    answer = input(f"Delete '{p}'? Type YES to confirm: ").strip()
    if answer != "YES":
        return "Cancelled by the user. Nothing was deleted."
    send2trash(str(p))
    return f"Moved {p.name} to the Recycle Bin"

TOOLS = [open_website, get_time, remember_fact, open_app, close_app, search_web,
         play_youtube, set_volume, take_screenshot, get_weather, add_note,
         read_notes, delete_file]

# ---------- Voice input ----------
def record(seconds):
    audio = sd.rec(int(seconds * SAMPLE_RATE), samplerate=SAMPLE_RATE,
                   channels=1, dtype="float32")
    sd.wait()
    return np.squeeze(audio)

def transcribe(audio, prompt=None):
    """float32 audio -> lowercase text"""
    if USE_WHISPER:
        segments, _ = stt_model.transcribe(
            audio, language="en", beam_size=5, initial_prompt=prompt
        )
        return " ".join(s.text for s in segments).strip().lower()
    pcm = (np.clip(audio, -1, 1) * 32767).astype("int16")
    data = sr.AudioData(pcm.tobytes(), SAMPLE_RATE, 2)
    try:
        return recognizer.recognize_google(data, language="en-IN").lower()
    except sr.UnknownValueError:
        return ""
    except sr.RequestError:
        print("Check your internet connection.")
        return ""

def listen(wait_limit=8):
    """Bolna shuru hone par record karta hai, chup hone par apne aap ruk jata hai."""
    print("Listening... speak now!")
    step = 0.2
    block = int(step * SAMPLE_RATE)
    chunks, started, quiet, waited = [], False, 0.0, 0.0
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32") as stream:
        while waited < MAX_COMMAND_SECONDS:
            data, _ = stream.read(block)
            data = np.squeeze(data)
            waited += step
            level = float(np.sqrt(np.mean(data ** 2)))
            if level >= SILENCE_LEVEL:
                started, quiet = True, 0.0
            elif started:
                quiet += step
            if started:
                chunks.append(data)
                if quiet >= END_SILENCE_SECONDS:
                    break
            elif waited >= wait_limit:   # itni der kuch nahi bola
                break
    if not chunks:
        return ""
    text = transcribe(np.concatenate(chunks))
    print("You (voice):", text)
    return text

def wait_for_wake():
    """Jab tak 'Hey Dudu' na suna jaye, chupchap sunta rehta hai."""
    print("Waiting for 'Hey Dudu'...  (Ctrl+C = stop)")
    while True:
        audio = record(WAKE_CHUNK_SECONDS)
        level = float(np.sqrt(np.mean(audio ** 2)))
        if DEBUG_LEVEL:
            print(f"mic level: {level:.4f}")
        if level < SILENCE_LEVEL:
            continue  # sannata, transcribe karne ki zarurat nahi
        text = transcribe(audio, prompt="Hey Dudu")
        if text:
            print("(heard):", text)
        if WAKE_REGEX.search(text):
            return

# ---------- Brain (Gemini + tools) ----------
def ask_ai(question):
    system = SYSTEM
    if memory:
        system += " Things you remember about the user: " + "; ".join(memory)

    history.append({"role": "user", "parts": [{"text": question}]})
    try:
        response = client.models.generate_content(
            model=MODEL,
            contents=history[-20:],
            config=types.GenerateContentConfig(
                system_instruction=system,
                tools=TOOLS,
            ),
        )
    except Exception:
        history.pop()
        raise
    answer = response.text or "Sorry, I do not know that."
    history.append({"role": "model", "parts": [{"text": answer}]})
    return answer

# ---------- Main loop ----------
if WAKE_MODE:
    speak("Hello, Utkrisht. Say Hey Dudu whenever you need me.")
else:
    speak("Hello, Utkrisht. How may I help you?")

awake = False

try:
    while True:
        if WAKE_MODE:
            if not awake:
                wait_for_wake()
                speak("Yes?")
                awake = True
                cmd = listen()
            else:
                cmd = listen(wait_limit=CONVERSATION_TIMEOUT)
                if not cmd:
                    awake = False   # kuch nahi bola, wapas so jao
                    print("(sleeping, say 'Hey Dudu' to wake me)")
                    continue
        else:
            typed = input("You (Enter = speak): ").strip()
            cmd = typed.lower() if typed else listen()

        if not cmd:
            if not WAKE_MODE:
                speak("Sorry, I did not catch that. Please try again.")
            continue

        words = cmd.replace("?", "").replace(".", "").replace(",", "").replace("!", "").split()

        # --- Memory commands (manual) ---
        if cmd.startswith("remember"):
            fact = cmd.replace("remember", "", 1).strip()
            memory.append(fact)
            save_memory(memory)
            speak("Okay, I will remember that.")
        elif cmd.startswith("my name is") or cmd.startswith("my nane is"):
            name = cmd.split(" is ", 1)[1].split(" not ")[0].strip()
            memory[:] = [m for m in memory if not m.startswith("my name is")]
            memory.append("my name is " + name)
            save_memory(memory)
            speak("Okay, I updated your name.")
        elif "what do you remember" in cmd or "what do you remind" in cmd:
            if memory:
                speak("I remember this: " + ". ".join(memory))
            else:
                speak("I do not remember anything yet.")
        elif "forget everything" in cmd:
            memory.clear()
            save_memory(memory)
            speak("I have forgotten everything.")
        elif "go to sleep" in cmd or "sleep now" in cmd or "stop listening" in cmd:
            speak("Okay, call me when you need me.")
            awake = False
        elif "exit" in words or "bye" in words or "goodbye" in words:
            speak("Goodbye!")
            break

        # --- Everything else goes to Gemini (tools + auto memory) ---
        else:
            try:
                speak(ask_ai(cmd))
            except Exception as e:
                speak("Something went wrong.")
                print("Error:", e)
except KeyboardInterrupt:
    print("\nStopped.")