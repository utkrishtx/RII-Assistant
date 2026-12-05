import pyttsx3
import webbrowser
import datetime
import random
import ollama

engine = pyttsx3.init()

SYSTEM = "Tum RII ho, ek friendly personal assistant. Hinglish mein chhote, simple jawab do (2-3 sentences)."
history = []

def speak(text):
    print("RII:", text)
    engine.say(text)
    engine.runAndWait()

def ask_ai(question):
    history.append({"role": "user", "content": question})
    response = ollama.chat(
        model="llama3.2",
        messages=[{"role": "system", "content": SYSTEM}] + history,
    )
    answer = response["message"]["content"]
    history.append({"role": "assistant", "content": answer})
    return answer

jokes = [
    "Programmer ko chai kyun pasand hai? Kyunki usme Java hota hai!",
    "Bug nahi, wo feature hai.",
    "Computer ne doctor ko kya kaha? Mujhe virus ho gaya hai!",
]

speak("Hello, main RII hoon. Kaise help karun?")

while True:
    cmd = input("Tum: ").lower()

    if "time" in cmd:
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
    else:
        try:
            speak(ask_ai(cmd))
        except Exception as e:
            speak("Kuch problem aa gayi.")
            print("Error:", e)