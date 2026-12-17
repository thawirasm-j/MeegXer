# The Windows runner for acceptance test 5

The workflow *Windows with Docker (nightly, weekly soak)*
(`.github/workflows/windows-docker.yml`, ROADMAP M12.7) runs acceptance test 5
(`TESTING.md` §A) every night: the static checks, the reference plugin images
built and checked in Docker, the whole test suite with those images (the
plugin tests, ASR against EEGLAB, the GUI with a plugin inserted while it
runs), and the 30-minute stability run with a plugin. GitHub's own Windows
runners cannot run Linux containers, so it runs on a Windows machine of yours,
registered as a *self-hosted runner*. This page sets that machine up once.

It runs at 19:41 UTC each night and by hand (*Actions → Windows with Docker
(nightly) → Run workflow*, on `main`). It never runs on pull requests.

## First: what a self-hosted runner on a public repository risks

A runner runs whatever a workflow sends it, with the rights of the account it
runs as. This workflow only runs code already merged into `main`. But
MeegXer's repository is public, and a pull request from a fork can carry a
changed workflow file asking for a self-hosted runner. Three settings close
that:

1. *Settings → Actions → General → Approval for running fork pull request
   workflows from contributors*: choose **Require approval for all external
   contributors**. A fork's workflows then wait for you; never approve one
   that changes `.github/workflows/` before reading the change.
2. Run the runner as a **dedicated standard (non-administrator) Windows
   account**, on a machine (or a virtual machine) with **no patient data,
   no credentials and no SSH keys** on it.
3. Keep the runner registered to this repository only (the steps below do),
   with the label `docker` that only this workflow asks for.

## Set up (once)

1. **The account.** As an administrator, make a standard local account for
   the runner, e.g. `meegxer-ci`, and let it use Docker:
   ```powershell
   net user meegxer-ci * /add
   net localgroup docker-users meegxer-ci /add
   ```
   Sign in as `meegxer-ci` for the rest.
2. **Docker Desktop** with the WSL 2 backend (`TESTING.md` §A1), set to
   *Start Docker Desktop when you sign in*. Check:
   `docker run --rm hello-world`. **Git** (`winget install --id Git.Git -e`).
   uv is not needed: the workflow installs it.
3. **The runner.** On GitHub: *Settings → Actions → Runners → New
   self-hosted runner → Windows, x64*. Run its *Download* commands in a
   folder on a **local disk** (e.g. `C:\actions-runner`; a network share
   fails, `TESTING.md` §A), then configure it with the token that page
   shows:
   ```powershell
   .\config.cmd --url https://github.com/thawirasm-j/MeegXer --token TOKEN --labels docker --name meegxer-windows
   ```
   When it asks *run as service?*, answer **N**: Docker Desktop runs in the
   signed-in user's session, which a service does not reach.
4. **Start it at sign-in**, so a restart does not leave it off:
   ```powershell
   $a = New-ScheduledTaskAction -Execute "C:\actions-runner\run.cmd" -WorkingDirectory "C:\actions-runner"
   $t = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
   Register-ScheduledTask -TaskName "GitHub runner (MeegXer)" -Action $a -Trigger $t
   Start-ScheduledTask -TaskName "GitHub runner (MeegXer)"
   ```
5. **Keep it signed in and awake** at 19:41 UTC: *Settings → System → Power*,
   never sleep when plugged in. If the runner is off, the night's job waits
   in the queue and GitHub cancels it after 24 hours. On Saturdays the
   job is the 8-hour soak instead (until about 04:30 UTC on Sunday): keep it
   awake through that night too.
6. **Check it:** *Settings → Actions → Runners* shows `meegxer-windows` as
   *Idle*; then *Actions → Windows with Docker (nightly, weekly soak) → Run workflow* on
   `main` (the *minutes* box shortens the stability run, e.g. `2`, for a
   first try). The run takes about two hours with 30 minutes of stability.

## Reading the results

- Each run's summary shows the stability result and its latency p95 (target
  under 150 ms); the full report is the run's `stability-windows` artifact.
- A failed step names the item of `TESTING.md` §A that failed (A2–A8).
- GitHub emails a failed scheduled run to the account that last changed the
  workflow's schedule.
- A green night stands for §A: before a release, link it in §A9's table
  instead of running §A by hand.

## Upkeep

- Images and caches grow: `docker system prune -af` once a month (as
  `meegxer-ci`); the workflow builds the images again.
- The runner updates itself. To remove it: *Settings → Actions → Runners →*
  the runner *→ Remove*, then `.\config.cmd remove --token TOKEN` in its
  folder and `Unregister-ScheduledTask "GitHub runner (MeegXer)"`.
