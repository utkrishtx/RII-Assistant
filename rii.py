import json
import os
import pyttsx3
import webbrowser
import datetime
import random
import ollama
import sounddevice as sd
import speech_recognition as sr

engine = pyttsx3.init()
recognizer = sr.Recognizer()

SAMPLE_RATE = 16000
SYSTEM = "Tum RII ho, ek friendly personal assistant. Hinglish mein chhote, simple jawab do (2-3 sentences)."
history = []

MEMORY_FILE = "memory.json"

def load_memory():
    if os.path.exists(MEMORY_FILE):
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def save_memory(facts):
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump(facts, f, ensure_ascii=False, indent=2)

memory = load_memory()

def speak(text):
    print("RII:", text)
    engine.say(text)
    engine.runAndWait()

def listen(seconds=5):
    print("Sun raha hoon... bolo!")
    audio = sd.rec(int(seconds * SAMPLE_RATE), samplerate=SAMPLE_RATE,
                   channels=1, dtype="int16")
    sd.wait()
    data = sr.AudioData(audio.tobytes(), SAMPLE_RATE, 2)
    try:
        text = recognizer.recognize_google(data, language="en-IN").lower()
        print("Tum (voice):", text)
        return text
    except sr.UnknownValueError:
        return ""
    except sr.RequestError:
        print("Internet check karo, voice recognition ke liye zaruri hai.")
        return ""

def ask_ai(question):
    history.append({"role": "user", "content": question})
    system = SYSTEM
    if memory:
        system += " User ke baare mein ye baatein yaad rakho: " + "; ".join(memory)
    response = ollama.chat(
        model="llama3.2",
        messages=[{"role": "system", "content": system}] + history,
    )
    answer = response["message"]["content"]
    history.append({"role": "assistant", "content": answer})
    return answer

jokes = [
    "Programmer ko chai kyun pasand hai? Kyunki usme Java hota hai!",
    "Bug nahi, wo feature hai.",
    "Computer ne doctor ko kya kaha? Mujhe virus ho gaya hai!",
]

speak("Hello, main RII hoon. Bolne ke liye Enter dabao, ya type karo.")

while True:
    typed = input("Tum (Enter = bolo): ").strip()
    cmd = typed.lower() if typed else listen()

    if not cmd:
        speak("Mujhe kuch sunai nahi diya, dobara try karo.")
        continue

    # --- Memory commands ---
    if cmd.startswith("remember") or cmd.startswith("yaad rakho"):
        fact = cmd.replace("remember", "", 1).replace("yaad rakho", "", 1).strip()
        memory.append(fact)
        save_memory(memory)
        speak("Theek hai, yaad rakh liya.")
    elif cmd.startswith("my name is"):
        fact = cmd.strip()
        memory.append(fact)
        save_memory(memory)
        speak("Theek hai, tumhara naam yaad rakh liya.")
    elif ("what do you remember" in cmd or "what do you remind" in cmd
          or "what do you member" in cmd or "kya yaad hai" in cmd):
        if memory:
            speak("Mujhe ye yaad hai: " + ". ".join(memory))
        else:
            speak("Abhi mujhe kuch yaad nahi hai.")
    elif "forget everything" in cmd or "sab bhool jao" in cmd:
        memory.clear()
        save_memory(memory)
        speak("Maine sab bhula diya.")

    # --- Fixed commands ---
    elif "time" in cmd:
        speak(datetime.datetime.now().strftime("Abhi %I:%M %p hua hai"))
    elif "youtube" in cmd:
        webbrowser.open("https://youtube.com")
        speak("YouTube khol raha hoon")
    elif "google" in cmd:
        webbrowser.open("https://google.com")
        speak("Google khol raha hoon")
    elif "github" in cmd:
        webbrowser.open("https://github.com/utkrishtx")
        speak("GitHub khol raha hoon")
    elif "joke" in cmd:
        speak(random.choice(jokes))
    elif "exit" in cmd or "bye" in cmd:
        speak("Bye!")
        break

    # --- Baaki sab AI ke paas ---
    else:
        try:
            speak(ask_ai(cmd))
        except Exception as e:
            speak("Kuch problem aa gayi.")
            print("Error:", e)