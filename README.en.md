# ClearProject

[简体中文](README.md) · **English**

Keep working in your usual coding assistant. ClearProject gives it a shared project map, task goals and a record of earlier decisions. Open the local workbench whenever you want to find the current files, inspect changes or hand work to someone else.

## Download

Choose **Code → Download ZIP** on [GitHub](https://github.com/AriaChen08/ClearProject) or [download the main branch](https://github.com/AriaChen08/ClearProject/archive/refs/heads/main.zip). Extract the archive and keep the folder containing `run.py` in a stable location. You'll need [Python 3.9 or later](https://www.python.org/downloads/). No third-party packages are required to run ClearProject.

Run the commands below in that folder. On Windows use `py -3` instead of `python3`, or `python` if that starts Python 3.9+ on your system.

## Try it first

Run `python3 run.py demo --open --port 0`, or use `Start-macOS.command` or `Start-Windows.cmd`. Keep the terminal open. It prints a practice folder and a local URL. Open the **practice folder** in Codex, not the tool folder. The sample report and task are in Chinese so you can see that switching the interface preserves the original text.

1. Edit `report.md` yourself. Under 人的补充, add “For classroom use only.” Save the file.
2. In a new chat, ask “Use ClearProject to explain the average in report.md. Preserve my note.”
3. In **Changes**, open the file to inspect the edited lines. Ask for a shorter explanation and use **History** to compare the rounds.

## Use your own project

Install the Codex skill once. It defaults to `~/.agents/skills/clearproject` and will not overwrite a customized installation.

| Platform | Install | Open the workbench manually |
| --- | --- | --- |
| macOS / Linux | `python3 run.py install-skill` | `python3 run.py workbench --root "/path/to/project"` |
| Windows | `py -3 run.py install-skill` | `py -3 run.py workbench --root "C:\path\to\project"` |

Open the **target project** in a new Codex conversation. Try “Use ClearProject to add a city filter to this site.” If needed, name the skill explicitly with `$clearproject`. Confirm the folder, plan and acceptance criteria before starting a new build. After linking, reopen the same directory and simply describe the change, e.g. “Reduce each practice set to three questions.” Installing the skill alone does not enroll unrelated folders. On the first linked CLI task the assistant saves the confirmed project goal and plan alongside the task. No separate form is required.

When the assistant records a completed round using the CLI, it links to **Overview** by default. Open **Changes** to compare files. If the link is missing, ask for the workbench or run the command above. To host it in the foreground, use `python3 run.py serve --root "/path/to/project" --port 0 --open` and stop with Ctrl+C.

### Interface language

Use the language selector in the header.

- **Auto** follows the latest conversation language reported for this project. Until then, a Chinese browser uses Chinese and other browsers use English.
- **中文** or **English** pins the interface for this browser and project. Select Auto to follow the assistant again. Blocking cookies can prevent the choice from persisting.
- An assistant following the updated guide runs `python3 run.py context --root "/path/to/project" --language en` or uses `zh`. ClearProject stores only the language code in `.clearproject/language.json` for this feature. It cannot read the chat window. Without a new signal, the previous choice stays active. On shared projects, the last signal wins.
- The visible workbench checks every three seconds. Open dialogs and unsaved settings defer switching. Files, task descriptions, history, command output and original diagnostics retain their original language.

### Other assistants and upgrades

Open **Project tools → Connect assistant** or run `python3 run.py link-agent --root "/path/to/project" --assistant claude` on a connected project. Start a new conversation in that folder.

| Assistant | Project instructions | CLI option |
| --- | --- | --- |
| Codex | AGENTS.md or an existing AGENTS.override.md | codex |
| Claude Code | CLAUDE.md | claude |
| Gemini CLI with eligible account or API access | GEMINI.md | gemini |
| Cursor or another AGENTS.md reader | AGENTS.md | agents |

Automatic sync requires an assistant that reads project instructions and can run local commands. For chat-only tools, preview shared context first and remove sensitive material before sharing. See the [protocol in Chinese](docs/protocol.md).

**Upgrading an existing project:** Keep its `.clearproject` directory. Stop the old server and use the new toolkit. If the installed skill is outdated, move the old skill outside the skills directory, preserve your customizations and install again. Run `link-agent` once per existing project to refresh the guide and local command path, then reopen the assistant. If a stale link still points to the old process, launch `serve --port 0` with the project root to get a fresh address.

## Edit together

Use your usual conversation. No second approval in the workbench is needed.

- **“Change the button to blue.”** Small changes within the agreed plan proceed directly. The assistant asks about unresolved choices or missing permission for a new plan, data deletion or publishing.
- **“I'm editing the homepage. Work on something else.”** The assistant puts that path on hold across sessions. Say “I'm done with the homepage” to resume from disk. Even without a hold, guarded edits check the version read and the exact text before writing. The assistant can retry independent edits after rereading.
- **“Move the peak period to 17:00–20:00.”** The assistant links the new decision to the previous one. New sessions receive current decisions. Find prior versions under **Handoff → Current decisions**. Previous proposals and checks need reevaluation.

The assistant interprets your request and calls the tools. Guarded edits cover mapped, editable UTF-8 files up to 1 MB. They cannot intercept external editors, direct writes, generators or unsaved input. Earlier decisions without explicit replacement links remain active.

## Check work and hand it off

- **Overview** shows the project’s goal, approach, constraints, acceptance criteria and searchable file tree. Expand **Current task** for this round only. The assistant can record established agreements for older projects without a form. General instructions are under **Project tools → Assistant rules**. Expand a folder or preview a file directly. **Project tools → Files** lists paths and roles.
- **Changes** compares against confirmation or task start when available. Save a manual checkpoint to distinguish your own edits from the next round.
- **History** saves a round when the assistant registers `progress ready`. It does not watch every keystroke. Saving does not approve proposals or change the review baseline.
- **Project tools → Handoff** shows acceptance criteria, checks, shared decisions and handoff records. A new session can read them from the same folder.

Small UTF-8 text is deduplicated in `.clearproject/history/`. Binary files and files over 1 MB retain only fingerprints. Keep backups or use Git. The legacy `snapshot` command records hashes only. Treat the metadata as private, since it can include previous file contents. Review generated files before sharing a project.

Project protections do not prevent outside writes. Take turns editing. Actor labels are declarations, not verified identities. Review registered commands before execution. The local service runs only configured argument arrays, with a 120-second limit per command and a 2 MB output limit. Use `["{python}", "-X", "utf8", "script.py"]` for portable Python checks.

## Development

The Python implementation and web UI are in `src/clearproject/`, assistant instructions in `skill/`, and exercises in `examples/`. The legacy static commands remain available. The bilingual interface is the live workbench.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 scripts/validate_cases.py
python3 scripts/package_tool.py
```

The packaging command also works as a standalone test on Windows with `py -3 scripts/package_tool.py`. It tests the extracted toolkit before writing `output/ClearProject工具包.zip`. Move `.github/test.yml` to `.github/workflows/test.yml` to enable the optional CI workflow.

[MIT License](LICENSE)
