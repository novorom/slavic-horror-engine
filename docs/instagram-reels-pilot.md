# Folklore Instagram Reels pilot (off by default)

This independent workflow takes the original 9:16 MP4 and the existing Spanish
`instagram.txt` from the exact successful scheduled GitHub artifact
`slavic-horror-reel`. It never re-encodes, replaces audio, generates copy, uploads a
Story, posts to TikTok, changes the YouTube job, or touches older posts.
It starts after the source workflow completes. The artifact and this pilot
must both be available on the default branch before the scheduled hand-off works.

## One-time setup (owner, only after approval)

- Connect the intended folklore Instagram **Creator or Business** account to
  Zernio via its Instagram Login. Verify its displayed @handle independently of
  TikTok. Use Zernio's free allowance: at most two connected accounts across
  the team; no card, no third account, no paid features. This pilot does not
  register/connect accounts or create a subscription.
- Store a minimally scoped Zernio API key in GitHub Actions secret
  `ZERNIO_API_KEY`; store the verified connected Zernio account's 24-character ID
  in `FOLKLORE_ZERNIO_INSTAGRAM_ACCOUNT_ID`. Store the exact Instagram handle
  in repo variable `FOLKLORE_INSTAGRAM_HANDLE`. Never paste secrets into code,
  issues, chat or workflow inputs.
- Leave `FOLKLORE_INSTAGRAM_REELS_ENABLED` unset or false. Optionally select
  **Run workflow** in GitHub with an existing successful scheduled source
  run's numeric ID. Manual runs only validate the original files; **no**
  auth, uploads, drafts or publishing requests go to Zernio.
- Only after a successful archive test, verified account, and explicit go-live
  approval, set `FOLKLORE_INSTAGRAM_REELS_ENABLED=true`. The next trusted normal
  scheduled run can create one Reel. No manual dispatch can publish. Unset the
  variable to stop.

## Protection and result

The pilot reads only a successful first-attempt scheduled run from this
repository's `master` and downloads only its named artifact. It refuses to
publish from a source over 18 hours old or from a publisher rerun. Zernio
deduplicates within 24 hours using a stable key derived from repository and
source run ID (independent of temporary video URL). No automatic retry occurs
after any uncertain response: check Zernio and the intended Instagram profile
before making a recovery decision. A success message appears only when Zernio
returns a published result for the exact account and a valid Instagram permalink.
Before posting the pilot independently checks the connected account's ID,
platform, active connection and username.

The file is streamed unchanged to the short-lived upload URL from Zernio;
storage gets no Zernio API key. Zernio issues a readable media URL so Instagram
can fetch the final video; [unpublished uploads expire in seven days](https://docs.zernio.com/guides/media-uploads).
No additional public hosting is set up. Test routing with
`python3 -m unittest discover -s tests -p test_instagram_reel_pilot.py`.

References: [Zernio pricing](https://docs.zernio.com/pricing),
[Instagram/Reels media rules](https://docs.zernio.com/platforms/instagram/media),
[post and idempotency contracts](https://docs.zernio.com/posts/create-post),
[connected account lookup](https://docs.zernio.com/accounts/list-accounts).
