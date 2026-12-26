# Local MusicBrainz shadow runner setup

This is the preparation guide for running the isolated MusicBrainz bulk-snapshot lane on a computer you control, with its runner workspace and shadow data stored on an external drive.

## Safety boundaries

- The existing MusicBrainz API collector is not changed by this setup.
- The local runner is only targeted by the manual `workflow_dispatch` workflow `.github/workflows/musicbrainz-jazz-shadow-local-runner.yml`.
- The workflow runs only from `main`, checks out `main`, has read-only repository permissions, and never publishes or writes to the live catalogue.
- Do not add this runner to any `pull_request` workflow. Do not run untrusted branches or PR code on a self-hosted runner.
- Do not put the runner registration token in the repository, an issue, a chat, or a workflow secret. Enter it only into the runner's local configuration prompt.
- The shadow workspace is `<runner-work-directory>/_musicbrainz_shadow/data/raw/musicbrainz`, separate from the existing collector and full-snapshot paths.

## What the computer and drive need

The current downloader uses the official MusicBrainz JSON and canonical snapshots, verifies available SHA-256 checksums, and conservatively requires at least **400 GiB free** before starting. The workflow checks this before downloading. It also requires `curl`, `tar`, `xz`, and `zstd`, plus Python 3.12 and network access to GitHub and the official MetaBrainz data host.

Use a reliable external drive with ample free space (400 GiB is the current hard preflight minimum; more is preferable). Keep the drive connected, mounted at a stable path, and the computer awake and online for the entire run. Do not unplug it during ingestion.

## Tomorrow's setup sequence

1. Confirm the computer's operating system (Windows, macOS, or Linux) and the external drive's available free space and filesystem. The exact download links and commands depend on that answer; do not install a guessed package or run a guessed command.
2. In the repository, open **Settings → Actions → Runners → New self-hosted runner**: https://github.com/matthew-monaco/jazz-recording-atlas/settings/actions/runners
3. Select the computer's operating system and architecture shown by GitHub. Follow the official runner download and verification steps shown on that page. Those steps include a short-lived registration token unique to the repository.
4. Download/extract the runner application to a local folder. Configure its **work directory** on the external drive (not the default internal disk location) and add the custom runner label `musicbrainz-shadow`. Do not configure it as a machine-wide service until we confirm the OS and account permissions.
5. During configuration, enter the temporary token locally when prompted. Never share it. Start the runner and leave its terminal/session open.
6. Confirm in **Settings → Actions → Runners** that the runner appears **Idle** with the `musicbrainz-shadow` label.
7. Dispatch **MusicBrainz jazz shadow ingestion (local runner)** from the Actions tab, selecting the `main` branch. The workflow will re-check free space and dependencies before any large download begins.

Official instructions: https://docs.github.com/en/actions/hosting-your-own-runners/managing-self-hosted-runners/adding-self-hosted-runners

## Important operating notes

- A self-hosted runner executes repository workflow code on your computer. Keep its use restricted to this trusted repository and this manual workflow. Never enable it for public pull requests.
- The runner must be online and the external drive mounted while a job is running. If either is unavailable, the job waits or fails; it cannot read the drive remotely.
- The first run may take many hours because it downloads and processes large upstream snapshots. The downloader retains checksum-verified files and can reuse completed downloads on a later run.
- The workflow uploads compact review outputs to GitHub Actions artifacts. The full raw snapshots and database stay on the external drive.
- The initial job is a shadow/review build only. It does not publish albums or alter the live catalogue.
- If the operating system is Windows, we should choose and validate a supported shell/toolchain before setup. WSL2 may be the cleanest route, but do not assume that until the machine is identified.
