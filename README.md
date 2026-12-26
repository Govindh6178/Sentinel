# Sentinel · Incident intelligence

[Open the browser inspector on Hugging Face](https://huggingface.co/spaces/Go78/Sentinel) · [Command-line workflows](#command-line-workflows)

Sentinel answers a practical question after a Python crash. Which code change should I inspect first?

**Start.cmd** opens your web workspace. **Agent.cmd** opens a desktop companion on the machine that holds your Git checkout. Both can run on one laptop. A separate server can host the web workspace over HTTPS.

## Investigation loop

The local agent runs three roles using separate structured requests to the selected model. One provider serves all roles. The public browser inspector operates independently and has no AI access.

1. **Investigator** chooses between the matched Git edit and nearby source. The coordinator can read only evidence already collected for this traceback.
2. **Repair agent** proposes a diagnosis, a regression check and optionally an edit. Sentinel checks that the original snippet is unique, overlaps the failing line and compiles after replacement.
3. **Reviewer** inspects the diff alongside the source and prior change. It can accept, request revision or withhold the patch. A revision includes the earlier candidate and feedback. There are at most two repair attempts and five model calls.
4. **Developer** checks the result, runs isolated tests and authorizes any draft PR. No model has a shell or repository write credentials.

In the workspace, open an incident and check Model review for the actual steps, elapsed time, outcome and reviewer feedback. A review is a hypothesis. Related mistakes can survive all three roles because they share a model.

## First run on Windows

1. Install Python 3.12 with Tk support if needed. Double-click Start.cmd. On a new checkout the launcher installs pinned packages into the project’s .deps directory. Keep the terminal open. Visit http://127.0.0.1:8765 if the browser does not open.
2. Create an account with a password of at least 12 characters. Use a unique password. This server has no password reset or email verification.
3. Open Agents, enter a recognizable name such as Billing laptop and generate a key. Copy it once. Keep it out of Git and screenshots.
4. Open Agent.cmd. Keep the default address for local use. Paste the key and connect. The key lives in memory. Save it in your password manager for the next run or revoke and replace it.
5. Select a trusted Git checkout matching the deployed revision. Paste a full Python traceback, including a file, line number and exception type. Begin with Git only. Click Analyze locally.
6. Read the exact JSON preview. It includes source excerpts and commit metadata. Check for sensitive information before clicking Send preview. To change it, edit the input and analyze again.
7. Refresh Overview or wait 30 seconds. Open the incident to compare the code, then resolve it after verifying the fix. A repeat report reopens it.

If you only want to verify the code, run **Check.cmd** after setup. The test suite builds temporary repositories, produces a real exception and checks account isolation without populating your workspace.

## Explain it in an interview

Suppose a developer removed a zero check in a billing function. A later commit added a comment above the function. When the service crashes, the newest commit looks suspicious. Sentinel follows the failing line backwards, skipping the comment and finding the earlier edit. The engineer then decides whether zero seats should be allowed, rejected or handled with a default.

| File | Responsibility |
| --- | --- |
| agent.py | Desktop UI, heartbeat every 25 seconds, local analysis, preview and outbound HTTP delivery |
| engine.py | Match the deepest tracked frame, walk up to 80 first-parent commits, translate shifted line numbers, optionally ask a model for a hypothesis and patch |
| cloud.py | Session authentication, agent keys, account isolation, SQLite transactions, recurrence tracking and patch downloads |
| templates/workspace.html and assets | Server-rendered pages, responsive styling and client-side filtering |
| test_cloud.py and test_sentinel.py | Account boundaries, real Git regression, recurrence, validation and retry behavior |
| app.py and templates/index.html | Earlier standalone mode retained for compatibility. Run separately on the same port with the cloud server stopped. Its cases.sqlite stays separate. |

### How reports move

The agent initiates every connection. The server cannot request files or run shell commands through this protocol. A heartbeat sends an empty JSON object and the agent credential. A report includes the selected source context, file name, change history, exception type and optional AI output. The agent does not upload the raw traceback or repository. The service stores reports in plaintext SQLite. Protect the database and its backups.

The server stores a hash of each random agent key. Anyone with the key can submit reports for that agent. Revocation blocks new submissions while preserving history. Duplicate detection is scoped to one agent and fingerprint. The fingerprint covers local checkout path, exception type, path, function and failing line contents. Each new analysis increments volume. The desktop client reuses an idempotency key for retries of the same preview for 24 hours. CLI sends count separately. Only the latest evidence is retained per incident. Optimistic version checks prevent an old tab from resolving a new recurrence.

### AI options

Git only needs no model. Ollama calls the local service on port 11434. Install Ollama separately and use `ollama pull qwen2.5-coder:3b` or set OLLAMA_MODEL. Gemini uses GEMINI_API_KEY and optional GEMINI_MODEL (default gemini-2.5-flash) on the agent machine. Gemini sends code context and Git excerpts to Google during analysis, before workspace submission. Use only with authorization. If a model fails, switch to Git only and analyze again.

On Windows LocalAI.cmd starts Ollama on loopback if installed. Keep the server running, then open Agent.cmd and select Ollama. To evaluate the local model, run python benchmark.py. Five synthetic Git regressions each include a subsequent line shift. The JSON records attribution, model decisions, elapsed time and exact single-statement AST matches against a reference. No generated code is executed. A different valid solution may fail this strict check.

A proposed edit must uniquely match a snippet overlapping the reported line and compile as Python. The model gets one retry after an invalid edit. Compilation does not establish correctness. Inspect the diff, check it in a disposable checkout with git apply --check and run regression tests. The server trusts the sending agent. Treat downloaded patches as untrusted.

## Hosting the workspace

For development use Python 3.12 in a virtual environment, install requirements.txt with pip, run python cloud.py and run python agent.py separately. Run python -m unittest -v for CI. Local sessions expire on server restart unless SENTINEL_SECRET persists. Accounts and reports persist in workspace.sqlite.

### Operations

- Public HTTPS registration defaults to closed. Bootstrap a private account with SENTINEL_SIGNUP=open behind an access-controlled proxy, then restart with registration closed. Existing accounts can still sign in. Use an external gateway to limit unauthenticated traffic.
- Check /health and /ready with the configured Host. The container checks readiness. Set alerts for failed probes and HTTP 429 responses. The report limit is 120 accepted reports per account per minute.
- Activity displays the latest 100 events for the current account. It excludes report contents and keys. Store the database on encrypted storage and plan retention for events and audit history.
- Run python maintenance.py workspace.sqlite /private/snapshot.sqlite to create a new integrity-checked backup. Restore by stopping the service, selecting the verified snapshot in SENTINEL_DB and restarting. Never mix an old WAL with the restored file. Keep backups private.
- This is a single-node deployment. It has no high availability, external penetration test, automatic retention policy or load certification.

For a single-container installation build with `docker build -t sentinel .`. Set SENTINEL_ORIGIN to your exact public HTTPS origin without a path, and SENTINEL_SECRET to a persistent high-entropy random secret of at least 32 characters in your host's secret manager. Run with these environment variables exported on the host.

```sh
docker run -d --name sentinel -p 127.0.0.1:8765:8765 -v sentinel-data:/data -e SENTINEL_ORIGIN -e SENTINEL_SECRET sentinel
```

Use a TLS reverse proxy preserving the original Host header. Restrict registration and rate-limit requests at the proxy before making it accessible. Check /health through the configured origin. Enter that same HTTPS origin in Agent.cmd. Back up the volume using SQLite-aware tooling. Do not share this SQLite volume across replicas.

## Scope

This is a single-instance application with separate personal accounts. Log monitoring, Docker verification and GitHub draft PR submission are separate CLI workflows. There is no team sharing, billing or email recovery. History stops at file creation or renames. Repeated lines, ambiguous file suffixes and revision mismatches can affect attribution. Source files must be UTF-8 Python under 128 KB. Reports must fit 256 KB. Incident search runs on the server in pages of 25.

## Command-line workflows

Use Ops.cmd after Start.cmd installs dependencies, or run python ops.py in the environment with requirements installed. Run from the project folder. Use trusted repositories only.

```sh
python ops.py clone Govindh6178/Sentinel ../sentinel-checkout
python ops.py watch ../billing ../service.log ../private-outbox
python ops.py send ../private-outbox/REPORT.json http://127.0.0.1:8765
python ops.py verify ../billing ../incident-1.patch
python ops.py pr ../billing ../incident-1.patch OWNER/billing
```

- **clone** downloads a public GitHub repository to a new folder using Dulwich. Match the deployed commit before investigating.
- **watch** follows new lines in a plain Python log, recognizes standard multiline tracebacks and writes Git evidence into a private folder. Start it before reproducing the issue. Use a folder outside both repositories. Protect these plaintext reports. It does not send them automatically. Interleaved, prefixed or custom exceptions may be missed.
- **send** needs SENTINEL_AGENT_KEY from your environment and asks for SEND after showing the report. Replace REPORT.json with an actual generated name. Repeated sends count as separate reports.
- **verify** needs Git and Docker with Linux containers. It applies one Sentinel-style Python patch in a scratch folder and tests an in-memory copy of tracked regular files from HEAD. Unittest discovery runs in python:3.12-slim with no network, host mounts or credentials, limited memory and a 120-second timeout. Use standard-library tests. A failing suite or zero discovered tests blocks publication. This workflow skips symlinks and submodules. A container cannot guarantee safety for hostile code.
- **pr** reruns verification, displays the proposed diff and requires you to type the destination owner/repo. Set GH_TOKEN only on the agent machine with contents and pull request write access to that repository. The default branch must exactly match local HEAD. A new branch and draft PR are created without merging. If GitHub rejects the PR after branch creation, the branch may remain. The API path uses a test double in CI.
- **inspector.html** runs offline or in the public Space. It aligns two pasted source revisions locally and identifies a changed block or a moved line. It does not use AI or access the private dashboard. The full desktop agent scans Git history.

## Verification

Run python -m unittest -v. The container integration test requires SENTINEL_CONTAINER_TEST=1 and a running Docker engine. CI enables it on Ubuntu and checks both a passing edit and the original failing version.

### CPU fallback

If GPU initialization stalls, start Ollama and use AgentCPU.cmd instead of Agent.cmd. For the benchmark set SENTINEL_CPU=1 in the shell before running python benchmark.py. The local provider permits up to 300 seconds for a cold request. The coordinator checks its time budget between calls.

