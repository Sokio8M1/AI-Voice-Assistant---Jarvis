"""
teminal_operations.py

Utility module to open platform terminals and automatically run or type pre-defined commands.
Designed to be imported into Jarvis/Friday/Edith and driven by voice or text.

Key features:
- Cross-platform native terminal spawn (Windows/macOS/Linux).
- Optional GUI automation mode (pyautogui + pyperclip) to paste & execute commands in the opened terminal.
- Predefined registry supports both:
    - shell command strings (will be executed in a new terminal)
    - Python callables (will be invoked directly, useful to call functions like `system_scan`)
- Accepts optional speak_func and input_getter so it integrates with Jarvis's `speak` and `listen`.
- Robust exception handling; methods return structured result dictionaries for programmatic handling.

Example usage:
    from teminal_operations import TerminalOperator, create_default_operator

    top = create_default_operator(speak_func=speak, input_getter=listen)
    top.register_command("update_system", "sudo apt update && sudo apt upgrade -y")
    top.register_command("run_sfc", system_scan)  # register callable defined in Jarvis module

    # Run by asking user (via listen or input)
    top.prompt_and_run(prompt_text="Which predefined command or shell command should I run?")

    # Run predefined by key
    top.run_predefined("run_sfc")
"""

from __future__ import annotations
import os
import platform
import subprocess
import time
import shlex
import logging
from typing import Callable, Optional, Dict, Any, Union

# Optional GUI automation
try:
    import pyautogui
    import pyperclip
    GUI_AVAILABLE = True
except Exception:
    pyautogui = None
    pyperclip = None
    GUI_AVAILABLE = False

from shutil import which

# Module logger
logger = logging.getLogger("teminal_operations")
if not logger.handlers:
    ch = logging.StreamHandler()
    ch.setFormatter(logging.Formatter("[%(levelname)s] %(asctime)s - %(message)s", "%H:%M:%S"))
    logger.addHandler(ch)
logger.setLevel(logging.INFO)


Result = Dict[str, Any]
CommandOrCallable = Union[str, Callable[..., Any]]


class TerminalOperationError(Exception):
    """Raised for terminal operation specific errors."""


class TerminalOperator:
    """
    TerminalOperator manages launching terminals and executing commands.

    Args:
        preferred_terminal: e.g. 'wt', 'powershell', 'cmd', 'gnome-terminal', 'konsole', 'xterm', 'Terminal.app'
        gui_automation: If True, use pyautogui/pyperclip to paste and press Enter in the opened terminal window.
        keep_open: If True, attempt to leave terminal open after executing the command.
        speak_func: Optional callable(text) to send spoken/text feedback (defaults to print).
        input_getter: Optional callable() -> str to obtain user input (e.g., Jarvis.listen). If None, falls back to input().
    """

    def __init__(self,
                 preferred_terminal: Optional[str] = None,
                 gui_automation: bool = False,
                 keep_open: bool = True,
                 speak_func: Optional[Callable[[str], None]] = None,
                 input_getter: Optional[Callable[[], str]] = None):
        self.platform = platform.system().lower()
        self.preferred_terminal = (preferred_terminal or "").strip() or None
        self.gui_automation = gui_automation and GUI_AVAILABLE
        self.keep_open = keep_open
        self.speak = speak_func or (lambda t: print(f"[teminal_operations] {t}"))
        self.input_getter = input_getter
        self.PREDEFINED: Dict[str, Dict[str, Any]] = {}  # key -> {"cmd": str|callable, "desc": str}
        self.available = self._detect_available_terminals()
        if self.preferred_terminal and self.preferred_terminal not in self.available:
            logger.debug("Preferred terminal '%s' not found in detected list", self.preferred_terminal)
            self.preferred_terminal = None
        if not self.preferred_terminal:
            # pick a sensible default
            candidates = ["wt", "powershell", "cmd"] if self.platform == "windows" else \
                         ["iTerm.app", "Terminal.app"] if self.platform == "darwin" else \
                         ["gnome-terminal", "konsole", "xterm", "lxterminal", "terminator"]
            for c in candidates:
                if c in self.available:
                    self.preferred_terminal = c
                    break
        logger.info("TerminalOperator initialized. platform=%s preferred_terminal=%s gui=%s",
                    self.platform, self.preferred_terminal, self.gui_automation)

    # ---------------------------
    # Public API
    # ---------------------------
    def register_command(self, key: str, cmd_or_callable: CommandOrCallable, description: str = "") -> None:
        """Register a predefined command (shell string or callable)."""
        if not key or not cmd_or_callable:
            raise ValueError("Key and command/callable required.")
        self.PREDEFINED[key] = {"cmd": cmd_or_callable, "desc": description}
        logger.info("Registered predefined command '%s' -> %s", key, description or str(cmd_or_callable))

    def unregister_command(self, key: str) -> bool:
        """Remove predefined command. Returns True if removed."""
        if key in self.PREDEFINED:
            del self.PREDEFINED[key]
            logger.info("Unregistered predefined command '%s'", key)
            return True
        return False

    def list_predefined(self) -> Dict[str, str]:
        """Return mapping of key -> description/representation."""
        return {k: (v.get("desc") or repr(v.get("cmd"))) for k, v in self.PREDEFINED.items()}

    def run_predefined(self, key: str, *args, terminal: Optional[str] = None, gui_automation: Optional[bool] = None) -> Result:
        """
        Run a predefined command by key.
        - If it is a callable, invoke it with provided args.
        - If it's a string, spawn a terminal and execute the string.
        """
        if key not in self.PREDEFINED:
            msg = f"Predefined command '{key}' not found."
            logger.warning(msg)
            return {"status": "error", "error": msg}

        entry = self.PREDEFINED[key]
        cmd = entry["cmd"]
        if callable(cmd):
            try:
                self.speak(f"Executing predefined callable '{key}'...")
                output = cmd(*args)  # allow the callable to return something
                return {"status": "ok", "type": "callable", "result": output}
            except Exception as e:
                logger.exception("Error executing callable for key %s: %s", key, e)
                return {"status": "error", "error": str(e)}
        else:
            # treat as shell command string
            return self.run(str(cmd), terminal=terminal, gui_automation=gui_automation)

    def prompt_and_run(self,
                       prompt_text: str = "Which command should I run?",
                       input_getter: Optional[Callable[[], str]] = None,
                       allow_predefined_lookup: bool = True,
                       terminal: Optional[str] = None,
                       gui_automation: Optional[bool] = None) -> Result:
        """
        Ask the user (via input_getter / self.input_getter / input) for a command to run.
        If the response matches a predefined key and allow_predefined_lookup is True, the predefined will be executed.
        """
        getter = input_getter or self.input_getter
        try:
            if getter:
                cmd = getter()
            else:
                cmd = input(f"{prompt_text}\n> ").strip()
        except Exception as e:
            logger.exception("Failed to obtain input from input_getter: %s", e)
            return {"status": "error", "error": "Failed to obtain user input"}

        if not cmd:
            self.speak("No command provided.")
            return {"status": "cancelled", "reason": "empty_input"}

        # check if the user gave the key of a predefined
        if allow_predefined_lookup and cmd in self.PREDEFINED:
            return self.run_predefined(cmd, terminal=terminal, gui_automation=gui_automation)

        # otherwise run as a shell command
        return self.run(cmd, terminal=terminal, gui_automation=gui_automation)

    def run(self, command: str, terminal: Optional[str] = None, gui_automation: Optional[bool] = None, wait: bool = False) -> Result:
        """
        Execute a shell command either natively (preferred) or via GUI automation.
        Returns a result dict:
            {"status":"ok"/"error", "type":"native"/"gui", "pid":int or None, "output":..., "error":...}
        """
        if not command or not isinstance(command, str):
            return {"status": "error", "error": "Command must be a non-empty string."}

        term = terminal or self.preferred_terminal
        use_gui = self.gui_automation if gui_automation is None else (gui_automation and GUI_AVAILABLE)
        if gui_automation and gui_automation and not GUI_AVAILABLE:
            logger.warning("GUI automation requested but not available; falling back to native mode.")
            use_gui = False

        logger.info("Running command (gui=%s) on terminal hint: %s => %s", use_gui, term or "<auto>", command)
        try:
            if use_gui:
                proc = self._run_with_gui_automation(command, term)
                return {"status": "ok", "type": "gui", "pid": getattr(proc, "pid", None), "output": None}
            else:
                proc = self._run_native(command, term)
                if wait:
                    try:
                        stdout = proc.communicate(timeout=300)[0] if proc else None
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        return {"status": "error", "error": "Command timed out", "pid": getattr(proc, "pid", None)}
                    return {"status": "ok", "type": "native", "pid": getattr(proc, "pid", None), "output": stdout}
                return {"status": "ok", "type": "native", "pid": getattr(proc, "pid", None), "output": None}
        except TerminalOperationError as toe:
            logger.exception("Terminal operation failed: %s", toe)
            return {"status": "error", "error": str(toe)}
        except Exception as e:
            logger.exception("Unexpected error running command: %s", e)
            return {"status": "error", "error": str(e)}

    # ---------------------------
    # Internal helpers
    # ---------------------------

    def _detect_available_terminals(self) -> Dict[str, str]:
        detected = {}
        if self.platform == "windows":
            if which("wt"):
                detected["wt"] = which("wt")
            if which("pwsh"):
                detected["powershell"] = which("pwsh")
            elif which("powershell"):
                detected["powershell"] = which("powershell")
            if which("cmd"):
                detected["cmd"] = which("cmd")
        elif self.platform == "darwin":
            if os.path.exists("/Applications/iTerm.app"):
                detected["iTerm.app"] = "/Applications/iTerm.app"
            if os.path.exists("/Applications/Utilities/Terminal.app") or os.path.exists("/Applications/Terminal.app"):
                detected["Terminal.app"] = "/Applications/Utilities/Terminal.app"
        else:
            for name in ("gnome-terminal", "konsole", "xterm", "lxterminal", "terminator", "xfce4-terminal", "tilix"):
                path = which(name)
                if path:
                    detected[name] = path
        return detected

    def _run_native(self, command: str, terminal: Optional[str]):
        plat = self.platform
        term = terminal or self.preferred_terminal

        # Windows
        if plat == "windows":
            if term and term.lower() == "wt" and which("wt"):
                cmd = ['wt', 'new-tab', 'powershell', '-NoExit', '-Command', command]
                logger.debug("WT native command: %s", cmd)
                return subprocess.Popen(cmd, shell=False)
            # powershell/pwsh
            pwsh = which("pwsh") or which("powershell")
            if term and (term.lower().startswith("powershell") or pwsh):
                pwsh_exec = pwsh or term
                cmd = [pwsh_exec, '-NoExit', '-Command', command]
                logger.debug("PowerShell native command: %s", cmd)
                return subprocess.Popen(cmd, shell=False)
            # fallback cmd
            cmdline = f'cmd.exe /k "{command}"'
            logger.debug("CMD native command: %s", cmdline)
            return subprocess.Popen(cmdline, shell=True)

        # macOS
        if plat == "darwin":
            # use osascript to open Terminal / iTerm and execute command
            try:
                if term and "iterm" in (term.lower() or ""):
                    osa = f'tell application "iTerm" to create window with default profile\n' \
                          f'tell application "iTerm" to tell current session of current window to write text "{command}"'
                    logger.debug("osascript (iTerm) script length %d", len(osa))
                    return subprocess.Popen(['osascript', '-e', osa])
                else:
                    osa = f'tell application "Terminal" to do script "{command}"'
                    logger.debug("osascript (Terminal) script: %s", osa)
                    return subprocess.Popen(['osascript', '-e', osa])
            except Exception as e:
                raise TerminalOperationError(f"macOS native spawn failed: {e}")

        # Linux / other Unix-like
        if plat == "linux" or "linux" in plat:
            # try known terminals with -e or -- bash -lc '<cmd>; exec bash' style to keep open
            if term and which(term):
                if "gnome-terminal" in term:
                    cmd = ['gnome-terminal', '--', 'bash', '-lc', f'{command}; exec bash']
                    return subprocess.Popen(cmd)
                if "konsole" in term:
                    cmd = ['konsole', '-e', 'bash', '-lc', f'{command}; exec bash']
                    return subprocess.Popen(cmd)
            # generic fallbacks
            if which("xterm"):
                cmd = ['xterm', '-hold', '-e', f'bash -lc {shlex.quote(command)}']
                return subprocess.Popen(cmd)
            if which("x-terminal-emulator"):
                cmd = ['x-terminal-emulator', '-e', f'bash -lc {shlex.quote(command)}']
                return subprocess.Popen(cmd)

            raise TerminalOperationError("No suitable native terminal available on this Linux system.")

        raise TerminalOperationError(f"Unsupported platform for native terminal execution: {self.platform}")

    def _run_with_gui_automation(self, command: str, terminal: Optional[str]):
        # GUI automation method: open a terminal and paste the command via clipboard & hotkey, then press Enter.
        logger.debug("Attempting GUI automation for command: %s", command)
        if not GUI_AVAILABLE:
            raise TerminalOperationError("GUI automation dependencies not available (pyautogui/pyperclip).")

        # Try to open the terminal app first
        try:
            proc = None
            if self.platform == "windows":
                if which("wt"):
                    proc = subprocess.Popen(['wt'])
                elif which("powershell") or which("pwsh"):
                    exe = which("pwsh") or which("powershell")
                    proc = subprocess.Popen([exe, '-NoExit', '-Command', ''])
                else:
                    proc = subprocess.Popen(['cmd.exe'])
            elif self.platform == "darwin":
                subprocess.Popen(['open', '-a', terminal or "Terminal"])
            else:
                # linux
                exec_path = None
                if terminal and which(terminal):
                    exec_path = which(terminal)
                else:
                    for cand in ("gnome-terminal", "konsole", "xterm", "lxterminal", "terminator"):
                        if which(cand):
                            exec_path = which(cand)
                            break
                if not exec_path:
                    raise TerminalOperationError("No terminal emulator available for GUI automation.")
                subprocess.Popen([exec_path])
        except Exception as e:
            logger.exception("Failed to open terminal window for GUI automation: %s", e)
            raise TerminalOperationError(f"Failed to open terminal window: {e}")

        # brief pause to allow window to appear & gain focus
        time.sleep(0.8)

        try:
            pyperclip.copy(command)
            # paste according to platform
            if self.platform == "darwin":
                pyautogui.hotkey('command', 'v')
            elif self.platform == "windows":
                pyautogui.hotkey('ctrl', 'v')
            else:
                # many terminals use ctrl+shift+v
                pyautogui.hotkey('ctrl', 'shift', 'v')
                # fallback to ctrl+v shortly after
                time.sleep(0.05)
            time.sleep(0.1)
            pyautogui.press('enter')
            logger.info("GUI automation pasted command and pressed enter.")
            return None
        except Exception as e:
            logger.exception("GUI automation failed: %s", e)
            raise TerminalOperationError(f"GUI automation failed: {e}")


# ---------------------------
# Convenience factory
# ---------------------------
def create_default_operator(speak_func: Optional[Callable[[str], None]] = None,
                            input_getter: Optional[Callable[[], str]] = None,
                            preferred_terminal: Optional[str] = None,
                            gui_automation: bool = False,
                            keep_open: bool = True) -> TerminalOperator:
    """
    Helper to create a TerminalOperator pre-wired to Jarvis speak/listen functions.
    Pass speak_func=Jarvis.speak and input_getter=Jarvis.listen when importing in Jarvis code.
    """
    return TerminalOperator(preferred_terminal=preferred_terminal,
                            gui_automation=gui_automation,
                            keep_open=keep_open,
                            speak_func=speak_func,
                            input_getter=input_getter)


# ---------------------------
# Module demo when executed directly
# ---------------------------
if __name__ == "__main__":
    # Simple CLI demo
    top = create_default_operator()
    print("Terminal Operations demo. Type 'exit' to quit.")
    while True:
        try:
            cmd = input("Command or predefined-key> ").strip()
            if not cmd:
                continue
            if cmd.lower() in ("exit", "quit"):
                break
            if cmd in top.PREDEFINED:
                res = top.run_predefined(cmd)
            else:
                # allow prefix 'pre:' to run a predefined key
                if cmd.startswith("pre:"):
                    key = cmd[len("pre:"):].strip()
                    res = top.run_predefined(key)
                else:
                    res = top.run(cmd)
            print("Result:", res)
        except KeyboardInterrupt:
            print("\nExiting demo.")
            break
        except Exception as e:
            logger.exception("Unhandled error in demo loop: %s", e)
            print("Error:", e)