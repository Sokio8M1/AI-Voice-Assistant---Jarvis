import os, sys, subprocess, json, platform
from PIL import Image, ImageTk
import tkinter as tk

ASSISTANT_DIR = os.path.join(os.path.expanduser("~"), "Desktop", "AI Assistant", "Jarvis_oLiteVersions")
REQ_FILE = "requirements.txt"
CONFIG_FILE = "config.json"
LOGO_PATH = os.path.join(ASSISTANT_DIR, "jarvis_logo.png")

def show_loading_interface():
    root = tk.Tk()
    root.title("J.A.R.V.I.S Setup")
    root.configure(bg="black")
    root.resizable(False, False)
    root.overrideredirect(True)
    img = Image.open(LOGO_PATH)
    img_tk = ImageTk.PhotoImage(img)
    w, h = img.size
    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()
    x = (screen_w // 2) - (w // 2)
    y = (screen_h // 2) - (h // 2)
    root.geometry(f"{w}x{h}+{x}+{y}")
    label_img = tk.Label(root, image=img_tk, bg="black")
    label_img.pack()
    status_var = tk.StringVar(value="Setting up J.A.R.V.I.S ...")
    status_label = tk.Label(root, textvariable=status_var, font=("Consolas", 20), fg="#00faff", bg="black")
    status_label.pack(pady=20)
    root.update()
    return root, status_var

def run(cmd, cwd=None):
    print(f"▶ {' '.join(cmd)}")
    subprocess.run(cmd, cwd=cwd, check=True)

def setup_assistant(status_var=None):
    os.makedirs(ASSISTANT_DIR, exist_ok=True)
    os.chdir(ASSISTANT_DIR)
    if status_var: status_var.set("Checking Python version...")
    version = sys.version.split()[0]
    if version != "3.12.8":
        print(f"⚠️ Warning: You are using Python {version}. Recommended is 3.12.8.")

    if status_var: status_var.set("Upgrading pip...")
    run([sys.executable, "-m", "ensurepip", "--upgrade"])
    run([sys.executable, "-m", "pip", "install", "--upgrade", "pip"])

    if status_var: status_var.set("Creating virtual environment...")
    if not os.path.exists(".venv"):
        run([sys.executable, "-m", "venv", ".venv"])

    python_bin = os.path.join(".venv", "Scripts", "python.exe") if platform.system() == "Windows" else os.path.join(".venv", "bin", "python3")

    req_path = os.path.join(os.path.dirname(__file__), REQ_FILE)
    if status_var: status_var.set("Installing dependencies...")
    if os.path.exists(req_path):
        run([python_bin, "-m", "pip", "install", "-r", req_path])
    else:
        print(f"❌ {REQ_FILE} not found!")

    config_path = os.path.join(ASSISTANT_DIR, CONFIG_FILE)
    if not os.path.exists(config_path):
        print("Creating default config.json...")
        default_conf = {
            "api_keys": {},
            "contacts": [],
            "settings": {
                "wake_word": "jarvis",
                "sleep_timeout": 30,
                "preferred_ai_model": "openrouter",
                "accessibility_mode": False,
                "voice_rate": 170,
                "voice_volume": 1.0,
                "WEATHER_LOCATION": "Dankuni, West Bengal, India",
                "gui_mode": "windowed"
            }
        }
        with open(config_path, "w") as f:
            json.dump(default_conf, f, indent=2)

    if status_var: status_var.set("Setup Complete! You may close this window.")
    print("✅ Assistant Setup Complete.")

def main():
    root, status_var = show_loading_interface()
    try:
        setup_assistant(status_var)
    except Exception as e:
        status_var.set(f"Setup failed: {e}")
        print(f"❌ Error: {e}")
    root.after(3000, root.destroy)
    root.mainloop()
    print("\n🎉 Setup finished! Run with: python run_all.py")

if __name__ == "__main__":
    main()