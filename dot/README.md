# Dot • Сказочки

```text
Astra/Muse → Spanish scenario → Dot on Mac ↔ local SQLite ledger (both projects)
                                    ↓ operator uses Flow web
                        motion takes + recorded WAV narration
                                    ↓ FFmpeg
                    MP4 + SRT + manifest → GitHub draft release
                                    ↓ manual ID + SHA-256
               Dot Flow QC → verify_reel → runner-local output/ → HELD
                                    ↓ future approved producer integration
          youtube-upload.yml → YouTube + digest-named artifact
                                    ↓ GH-AUTO-001 followers
               Buffer/TikTok • Zernio/Instagram • Telegram (receipt required)
```

Only the top path through HELD runs here. The manual workflow requires the default branch and ends on a disposable runner. It has no upload or sender step. The current static producer remains available. These additions share no changed paths with [GH-AUTO-001 #24](https://github.com/novorom/slavic-horror-engine/pull/24).

## Dot on Roman’s Mac

Use one local OS user and one operator across both projects. Keep all work outside the repository. Use Python 3.11, FFmpeg with libass, libx264, loudnorm and ffprobe, and GitHub CLI signed into the intended repository with push access. Check available filters with `ffmpeg -filters`. Use the existing free allowances only. Stop on any paid prompt, upgrade, refill or uncertain entitlement.

From this checkout’s root, prepare a venv and a private work directory.

```sh
umask 077
python3.11 -m venv "$HOME/.dot-venv"
source "$HOME/.dot-venv/bin/activate"
python -m pip install -r dot/requirements.txt
work="$HOME/Dot/folklore/take01"
mkdir -p "$work"
cp dot/example.json "$work/story.json"
```

1. Astra or Muse edits the example before reservation. Use a fresh lowercase scenario ID per revision, project `folklore`, 9:16, one visual style and one stable character description. Supply Spanish topic, title, caption, description and 1–5 separate hashtags. Each of 3–10 scenes specifies integer seconds (3–10, sum 25–35), an action/camera prompt, spoken script and one plain subtitle. Keep text readable on a phone. The scenario contract lives under `properties.scenario` in [schema.json](schema.json).
2. Run `python dot/worker.py reserve 10 "$work/story.json"` replacing 10 with the maximum displayed free credit cost. For shared rotation pass both projects’ story paths each time. The result starts with job ID, project, scenario ID, scene number and opaque slot. Use the selected story’s directory. Confirm the slot, free balance, reset and quote in Flow before spending. The operator alone handles sign-in, any challenges and generation. Use only individually authorized slots where permitted by Google. Never pool entitlements to evade a limit, share cookies, automate logins or use a paid fallback.
3. Paste the printed aspect, timing, style, character and prompt in Flow. Use the same approved reference where supported. Select a portrait take at least as long as the scene. Check motion throughout, continuity, face, hands, cut points, framing and stray text. Save scene 1 as `1.mp4` next to its story. Record the corresponding narration as `1.wav` starting at the cut, 0.5 seconds to the scene length. Repeat with 2, 3, etc. Dot trims and center-crops video, replaces Flow audio, pads narration, normalizes, burns subtitles and muxes a timed text track.
4. Immediately settle each generation. For example, `python dot/worker.py settle 1 accepted 10 "$work/1.mp4"`. Substitute the actual job ID and charge. Record failures too, e.g. `settle 2 rejected 10` or `settle 3 exhausted 0` with the same command prefix. If the quote increases, cancel before spending and settle rejected at zero. A crash leaves a pending reservation. The next reserve reports its ID. Reconcile it with Flow before continuing. Keep accepted sources unchanged.
5. Build in the matching repository and run offline checks. Use new output directories on retries. Watch the entire MP4 with player subtitles disabled to check burned text, narration alignment and motion. Listen for clicks and confirm the approved Spanish script.

```sh
python dot/worker.py build "$work/story.json" "$work/ready"
pin=$(shasum -a 256 "$work/ready/manifest.json" | cut -d ' ' -f 1)
touch "$work/history"
python dot/qc.py "$work/ready" "$pin" "$work/preview" "$work/history"
```

6. For private intake, run `python dot/worker.py upload "$work/ready"`. Keep the printed digest and numeric ID at the end of the release API URL. After merge approval and merge, select **Actions → Dot Flow QC → Run workflow → master**, enter both. Read measured values in the step log. An empty local history skips past artifact comparisons locally. Actions checks repository history. Fix errors and repeat with a fresh bundle. Never publish the draft.

## Shared queue and spend

Both workers use `~/.dot-flow.sqlite3`. An immediate transaction allows one pending job. The first story wins ties. Alternate projects while both have work, then drain remaining scenes in input order. A single path gives a priority override. Rotate s1 through s7 after each reservation. The jobs table records date, quoted cost while pending, actual cost at settlement, scene, slot, project and outcome. Accepted takes enter the manifest. Rejected charges remain in the ledger and count against the cap.

Skip exhausted slots for the UTC day and any slot where spent plus quote exceeds 50. If none qualify, stop until the next UTC day **and** a confirmed provider reset. UTC is a local accounting boundary. Check actual free balance every time, including other usage. Mark unavailable slots exhausted. Keep the ledger through rollbacks.

At most 7 × 50 = 350 free credits per day if all seven are eligible. At fixed cost c, the ceiling is 7 × floor(50/c) attempts. At 10 credits this gives 35 clips or 8 four-scene reels with 3 clips left. At 20 it gives 14 clips or 3 reels with 2 left. At 10 with 80% usable takes expect about 28 clips or 7 reels. Actual UI prices, resets and retries determine throughput.

## Transport and QC

These repositories are public. Unpublished release drafts keep work in the existing GitHub account behind push access and avoid public workflow artifacts and Git history. Drafts are visible to collaborators with push access. The workflow requests contents write for draft listing and actions read for history. Only the fetch step receives GH_TOKEN explicitly. Checkout disables persisted credentials. The fetcher uses read operations and fixed asset names. [GitHub release permissions](https://docs.github.com/en/rest/releases/releases#list-releases)

A draft named `dot-<manifest SHA-256>` holds exactly video.mp4, subtitles.srt and manifest.json. Version 1 binds the complete scenario, finish time, accepted credits, MP4 and SRT hashes, and ordered 1-based scene receipts (slot, generation settlement time, spent and original MP4 hash). Times use ISO 8601 with zone. Source hashes provide Mac provenance. The runner recomputes the two delivered asset hashes and the independently supplied manifest pin. Delete incomplete drafts in Releases after verifying ID and draft status before retrying. Delete reviewed drafts after retention approval. To swap storage, replace worker.upload and intake.fetch together, preserve the three filenames and out-of-band pin, then remove draft permissions.

* Require MP4 with exactly H.264 yuv420p 1080×1920 at 30 ±0.01 average fps, AAC and mov_text. Container 25–35 s, track starts within 50 ms of zero and lengths within 100 ms of script. Decode fully with FFmpeg. Require mean −32 to −10 dBFS and peak −18 to −0.1 dBFS via volumedetect.
* Compare both extracted and sidecar SRT to the cumulative scene timeline, exact millisecond boundaries, numbering, count and text. This checks scene alignment. The operator checks speech and burned glyphs. Sample 54×96 grayscale at 2 Hz per scene. At least a third of adjacent pairs must average ≥1 intensity unit of change. This rejects stills but cannot judge animation quality.
* Byte ceilings are conservative pipeline limits. YouTube 300,000,000, Buffer 104,857,600, Zernio 300,000,000, Telegram 50,000,000. All must pass. Caption plus tags ≤1,024 UTF-16 units. Build instagram.txt and tiktok.txt from caption and tags, youtube.txt from title then description and tags. Include thumbnail.jpg, metadata.json, video.mp4 and subtitles.srt. Existing Buffer input checks and verify_reel enforce Spanish, thumbnail and duplicate checks before atomic handoff.
* Reproduce offline with `python -m pip install pytest pyyaml`, `python -m pytest dot tests/test_legacy_sender_retired.py` (use tests/test_reel_workflows.py after GH-AUTO-001), and `actionlint .github/workflows/dot-flow.yml`. Fixtures use synthetic motion and tones.

## Muse gate and rollback

Require Muse’s explicit merge receipt separately from public delivery authorization. Keep schedules disabled, AUTO_PUBLISH_ENABLED and channel flags off, senders HELD. A successful dry run grants no delivery rights. For release, record Muse’s approval of the specific draft ID, manifest and video hashes, Madrid date, QC run, platforms, caption and free service availability. Require the producer job’s protected GitHub environment to have Muse as required reviewer with self-review disabled. Verify the exact pin before approving each run.

After GH-AUTO-001 and separate launch authorization, use a reviewed producer PR. Keep its name, job and upload step names, concurrency, duplicate verifier, artifact upload and YouTube receipt. Give it draft listing access (contents write), retain actions read, add the protected environment and replace the static render steps after Python setup with this step. Preserve the producer's dependencies for YouTube. Restrict the live job to the existing first-attempt scheduled condition. Keep manual previews in Dot Flow QC.

```yaml
- uses: ./dot
  with:
    draft_id: ${{ vars.DOT_DRAFT_ID }}
    manifest_sha: ${{ vars.DOT_MANIFEST_SHA }}
```

Set those variables and DOT_MUSE_APPROVAL to `YYYY-MM-DD:<manifest SHA-256>` for the approved Madrid day. The composite checks caller, date, pin and attempt. Only with explicit schedule authorization activate GH-AUTO-001’s producer trigger and AUTO_PUBLISH_ENABLED plus approved follower flags. Confirm Buffer target, Instagram account/handle and Telegram legacy isolation and activation timestamp first. Telegram requires the YouTube receipt. Clear approval after delivery. On ambiguous provider results reconcile receipts before any retry. No variable alone activates publishing in this PR.

Dry QC uses the built-in GITHUB_TOKEN. Verify future sender secret names privately.

* YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN, BUFFER_API_KEY
* ZERNIO_API_KEY, FOLKLORE_ZERNIO_INSTAGRAM_ACCOUNT_ID, FOLKLORE_TELEGRAM_BOT_TOKEN

For this repository close the unmerged Dot PR to abandon it. After merge disable Dot Flow QC, cancel active runs, stop the Mac queue and remove only confirmed Dot drafts. If a later activation landed, turn off AUTO_PUBLISH_ENABLED and follower flags, clear DOT_MUSE_APPROVAL and revert that activation first. Use the Dot PR’s **Revert** button targeting `master`, review that only dot/ and .github/workflows/dot-flow.yml are removed, run the existing workflow tests and obtain Muse’s receipt for the revert PR. Preserve GH-AUTO-001 and the shared ledger.
