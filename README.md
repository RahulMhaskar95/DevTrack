<div align="center">

# ⏱️ DevTrack

**Offline screen time, file and Java progress tracker for Windows**

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows-0078D6)
![Dependencies](https://img.shields.io/badge/Dependencies-none-ff8a3d)
![Data](https://img.shields.io/badge/Data-100%25%20local-2ea44f)

*See where your coding hours go, without sending them anywhere.*

</div>

---

## ✨ Features

| | |
|---|---|
| 🖥️ **App usage** | Time spent in the active window, paused when you're idle |
| 📊 **Hourly activity** | Screen time by local hour for today, the last 7 days or 30 days |
| 📄 **File tracking** | File names from window titles, with the app used |
| 🧠 **IDE insights** | Project names from IntelliJ IDEA, Eclipse, VS Code and more |
| ☕ **Java progress** | Daily goal, streak, 14-day heatmap and weekly comparison |
| 🧩 **Topic spotting** | Collections, streams, Spring, testing and other topics in saved `.java` files |
| 🔀 **Git commits** | Recent commit history from local repositories in watched folders |
| 📝 **Learning journal** | A short note on what you learned each day |
| 📤 **CSV export** | Your usage history, ready for a spreadsheet |

## 🚀 Quick start

1. Install [Python 3.11+](https://www.python.org/downloads/) and tick **Add Python to PATH**.
2. Get the code:
   ```bat
   git clone https://github.com/RahulMhaskar95/DevTrack.git
   cd DevTrack
   start.bat
   ```
3. The dashboard opens at `http://127.0.0.1:8765`.

No `pip install` needed.

## ⚙️ Settings

Change these from **Settings** on the dashboard.

| Setting | Default |
|---|---|
| Project folders | `~/IdeaProjects`, `~/eclipse-workspace`, `~/git` |
| Daily Java goal | 30 minutes |
| Pause after idle | 5 minutes |
| Start with Windows | Off |

## 🔍 How it works

```mermaid
flowchart LR
    A[Active window] -->|every 2 s| D[(SQLite on your PC)]
    B[Project folders] -->|about every 30 s| D
    G[Local Git history] -->|about every 30 s| D
    D --> C[Local dashboard]
```

## 🔒 Privacy

DevTrack makes no internet calls, and its dashboard is reachable only from your own PC. Git history, window titles and notes can be private, so `.gitignore` keeps your database, settings, logs and exports out of Git.

## ⚠️ Limitations

- A file appears only if the app shows its name in the window title.
- Git commits are read from local repositories inside watched folders and shown for the selected date range (up to 30 days).
- Hourly activity is tracked from the first run of this version; older usage has no hour-level history.
- Saves are detected only in your project folders, while DevTrack runs or at its next start.
- Line counts include pasted and pulled code.
- Topic spotting is simple pattern matching. It shows exposure, not skill.

---

<div align="center">

Built by [Rahul Mhaskar](https://github.com/RahulMhaskar95), inspired by [StreakForge](https://github.com/RahulMhaskar95/Streakforge) 🔥

</div>
