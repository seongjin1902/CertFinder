import os, subprocess, plistlib

home = os.path.expanduser("~")
work = f"{home}/Documents/CertFinder"
label = "com.certfinder.server"
plist_path = f"{home}/Library/LaunchAgents/{label}.plist"

data = {
    "Label": label,
    "ProgramArguments": [
        f"{home}/Documents/QuizApp/venv/bin/uvicorn",
        "main:app", "--host", "0.0.0.0", "--port", "8001",
    ],
    "WorkingDirectory": work,
    "RunAtLoad": True,
    "KeepAlive": True,
    "StandardOutPath": f"{work}/server.log",
    "StandardErrorPath": f"{work}/server.err.log",
}

with open(plist_path, "wb") as f:
    plistlib.dump(data, f)

subprocess.run(["launchctl", "unload", plist_path], stderr=subprocess.DEVNULL)
subprocess.run(["launchctl", "load", plist_path], check=True)
print("등록 완료:", plist_path)
