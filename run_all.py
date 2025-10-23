import os, sys, subprocess, platform

ASSISTANT_DIR = os.path.join(os.path.expanduser("~"), "Desktop", "AI Assistant", "Jarvis_oLiteVersions")

def run_assistant():
    print("🚀 Starting Assistant...")
    os.chdir(ASSISTANT_DIR)
    python_bin = os.path.join(".venv", "Scripts", "python.exe") if platform.system() == "Windows" else os.path.join(".venv", "bin", "python3")
    if not os.path.exists(python_bin):
        print("❌ venv not found! Run setup_all.py first.")
        sys.exit(1)
    if os.path.exists("Jarvis_v15o.py"):
        target = "Jarvis_v15o.py"
    else:
        print("❌ Could not find Jarvis Main Script File!")
        sys.exit(1)
    return subprocess.Popen([python_bin, target], cwd=os.getcwd())

def main():
    print("=== Starting Jarvis ===")
    proc = run_assistant()
    try:
        proc.wait()
    except KeyboardInterrupt:
        print("\n🛑 Shutting down...")
        proc.terminate()

if __name__ == "__main__":
    main()