# Plex IMDb Poster Tool
**Community edition 1.1 · Windows · Personal use**

Add a yellow IMDb score badge and optional video resolution to your existing Plex movie posters. No TMDb API key or Kometa installation required.

![Illustrative before-and-after with fictitious artwork](docs/preview.png)

*The example uses fictional artwork and an illustrative score. The tool uses actual IMDb dataset ratings for matched movies.*

[Printable how-to (PDF)](docs/How-To.pdf)

## What it does

- Connects to the Plex Media Server running on the same Windows PC (127.0.0.1:32400).
- Reads the official IMDb downloadable ratings dataset, cached locally and refreshed on runs when older than 24 hours.
- Matches existing Plex IMDb IDs exactly; skips ambiguous IDs, missing scores, and invalid or missing poster art.
- Creates an up-to-five-movie, local browser preview. Uploads only after explicit approval.
- Backs up each original before uploading, avoids stacking its own overlays, and offers restoration.
- Optionally displays resolution (e.g. SD, 720p, 1080p, 4K), using the highest recognized resolution among Plex media versions.

## Requirements

- Windows 10/11 and a running Plex Media Server on the **same PC**; use a Windows account with access to the server.
- Python 3.14 recommended (3.12–3.14 targeted); install from [python.org](https://www.python.org/downloads/).
- An internet connection for the IMDb dataset and Pillow installation, plus adequate local disk space.
- A Plex server owner/administrator token. The tool attempts to read the Windows registry token or accepts it in a hidden prompt. Never post, email or commit a token.
- Personal, non-commercial use only. See the [IMDb dataset terms](https://data.imdb.com/non-commercial-datasets/) and [licensing guidance](https://help.imdb.com/article/imdb/general-information/can-i-use-imdb-data-in-my-software/G5JTRESSHJBBHTGX).

## Quick start

1. Download this repository as a ZIP (GitHub **Code → Download ZIP**), or use the release ZIP. Extract all files to a permanent writable folder, e.g. Documents\Plex-IMDb-Poster-Tool.
2. Install Python if required. Double-click **Setup.bat** and confirm Y. This creates a virtual environment and installs Pillow from PyPI. It does not modify Plex.
3. Double-click **Run-Plex-IMDb-Tool.bat**. A menu appears. If the registry token isn't available, obtain a temporary token using [Plex's official instructions](https://support.plex.tv/articles/204059436-finding-an-authentication-token-x-plex-token/) and paste it only into the hidden local prompt.
4. Select **1** (Preview / optional five-movie test). Choose a movie library by number; you can also enter a comma-separated list, or A for all listed movie libraries.
5. Choose whether to add resolution badges. The first run downloads the compressed dataset from IMDb. A local browser preview opens with up to five before/after comparisons.
6. Review the results. Press Enter to leave Plex unchanged, or type **APPLY TEST** to upload only the displayed test posters.
7. Verify the test directly in Plex. Reload the Plex web app or reopen the movie library if old cached artwork remains. Do not continue if any poster looks wrong.
8. Select **2** to apply or update the full selected library. An approved, verified test is required first. Type **APPLY ALL** to confirm. Leave Plex and the command window running. Larger libraries may take hours and several GB of storage.

## Updates and restore

Run option 2 again manually when new movies arrive or ratings need updating. The program uses backed-up source artwork and skips unchanged results; not all movies necessarily receive an overlay. Automation is not included in this edition.

To restore backed-up originals, select **3** and type **RESTORE**. This considers all tracked artwork for the current server. An interrupted write may require a separate **RESTORE PENDING** confirmation. Externally changed posters are skipped except when explicitly authorizing restoration of pending entries. The image is restored, not the original Plex poster selection or lock metadata.

**Keep and separately back up the complete data folder.** It contains original artwork and state files; never put this folder on GitHub. Disable competing poster-overlay utilities first; this tool cannot detect other overlays already baked into your artwork.

## Troubleshooting

| Symptom | What to do |
|---|---|
| Setup cannot find Python | Install Python 3.14 and restart the terminal, or use a supported version on PATH. |
| Plex connection fails / HTTP 401 | Ensure the server is running locally and use a valid owner token. See the Plex support link above. |
| No eligible posters | Ensure movies are correctly matched in Plex and carry IMDb IDs. Some IMDb titles have no rating. Try another library. |
| IMDb download fails | Check internet access; retry once the dataset is reachable. The tool stops rather than silently using stale data. |
| Posters changed elsewhere | The tool skips them to avoid destroying new artwork; inspect the original/current poster before further changes. |
| An upload cannot be verified | Stop and inspect Plex. Use restore if needed; do not delete the backups. |

## Scope and status

An earlier, customized edition was used successfully for a five-movie trial on a Windows Plex server. This community edition generalizes movie-library selection and installation. Its core logic and generalized library selection are tested with synthetic images and simulated Plex operations; it has not been end-to-end tested on every Windows/Plex configuration. Always use the preview first.

This is an independent, unofficial utility, not affiliated with Plex, IMDb or TMDb. Source code is provided as-is. Only share the clean source/package (not your locally downloaded dataset, personal posters, preview files, backups or credentials).

**Information courtesy of IMDb (https://www.imdb.com). Used with permission.**

IMDb ratings are provided subject to IMDb's [personal non-commercial terms](https://data.imdb.com/non-commercial-datasets/). The repository does not contain IMDb data or copyrighted movie posters.
