<p align="center"><img src="installer/clip.png" width="96" alt="Clip Studio"></p>

# Clip Studio

**Drop one long video. Get captioned 9:16 clips with any sound, posted for you.**

Clip Studio runs on your own Windows PC. It finds the moments people can't scroll past, cuts them into vertical clips with bold word-by-word captions, adds any sound you want (Brazilian phonk, sped-up, drill, your own audio), and posts to TikTok, Instagram, YouTube Shorts and X.

---

## Install in one line

**Windows 10 / 11** — press the Windows key, type `PowerShell`, press Enter, paste this and press Enter:

```powershell
powershell -ExecutionPolicy Bypass -c "[Net.ServicePointManager]::SecurityProtocol=[Net.ServicePointManager]::SecurityProtocol -bor 3072; irm https://raw.githubusercontent.com/OlatokunboAjayi/clip-studio/main/installer/install.ps1 | iex"
```

That's it: 2 to 15 minutes depending on your internet. Clip Studio opens in your browser, and a **Clip Studio** icon lands on your desktop for next time.

<details><summary><b>Prefer a download?</b></summary>

1. Download **[ClipStudio.zip](https://github.com/OlatokunboAjayi/clip-studio/releases/latest/download/ClipStudio.zip)**.
2. Right-click the zip › **Properties** › tick **Unblock** › OK. Then right-click › **Extract All**.
3. Double-click **Install Clip Studio (Windows).bat**. If a blue "Windows protected your PC" box appears, click **More info** › **Run anyway** (Clip Studio is new, so Windows doesn't recognize it yet).

</details>

---

## Full setup (5 minutes)

### 1. Activate
Paste the license key from your purchase email when Clip Studio asks.

### 2. Make your first clips
1. **Create** tab › drag in a video, or paste a YouTube / Twitch / TikTok link.
2. Tick *I own this video or have permission*.
3. Watch the progress bar. Your clips show up in the **Clips** tab.

The first video takes longer: Clip Studio downloads its speech model once.

### 3. Pick a sound
- **Sounds** tab › tap a preset like **brazilian phonk** or search anything › **Add**.
- Or paste any link (TikTok, YouTube, SoundCloud) or drop in an audio/video file.
- On a clip, press **Sound** to choose it, start it at the drop, or tick **Sound only** to replace the video's audio.
- Meme sound effects (boom, whoosh, ding…) land on the hook and the big moment. Add your own in Settings.

> Some platforms mute or claim clips that use copyrighted songs. Original or royalty-free sounds are safest.

### 4. Connect posting (optional)
1. Make an account at **[upload-post.com](https://upload-post.com)** and connect your TikTok, Instagram, YouTube and X there.
2. Copy your **API key** and the **profile name** you connected them to.
3. Clip Studio › **Settings** › **Posting** › paste both › **Save & test**.
4. Press **Post** on any clip, now or scheduled. Or tick *Post new clips automatically*.

Upload-Post's free plan covers 10 posts a month (no TikTok). TikTok posting needs their Basic plan. You can always **Download** clips and post them yourself.

### 5. Tune it
**Settings** › clips per video, clip length, caption color, speech accuracy.
Optional **AI boost**: add an Anthropic API key and Clip Studio also checks video frames for stronger openings.

---

## Plans

| Plan | Price | Clips |
|---|---|---|
| **Lifetime** | $500 once | No limit. Includes all 1.x updates |
| **Starter** | $300 once | 40 a month. Includes all 1.x updates |
| **Unlimited** | $100 a month, renews until you cancel | No limit while active (add it to Starter) |

Buy at **[YOUR GUMROAD LINK]**. One license works on up to 3 of your own computers.

---

## What you need
- 64-bit Windows 10 or 11, a processor from about 2012 or newer
- 8 GB memory, about 3 GB free space
- Internet for the install, the first run (a one-time 480 MB speech model), sound search and posting
- Mac: coming soon

## Troubleshooting
| Problem | Fix |
|---|---|
| Install says *Network hiccup* | It retries by itself. On very slow Wi-Fi it can take 15 minutes. Run it again if it stops. |
| Windows: "Windows protected your PC" | Click **More info** › **Run anyway**. |
| Antivirus removed a file (ffmpeg, uv) | Windows Security › **Protection history** › restore it, then run the installer again. Don't turn your antivirus off. |
| "The speech engine will not start" | Install the [Microsoft Visual C++ Redistributable (x64)](https://aka.ms/vs/17/release/vc_redist.x64.exe) and run the installer again. |
| First video is slow or stops | The speech model (480 MB) downloads once. If it stops, reopen Clip Studio and it continues. |
| Update Clip Studio | A banner appears in the app when there's an update: press **Update now**. |
| Uninstall | Start Menu › **Uninstall Clip Studio**, or Settings › Apps. Your clips are kept unless you choose to delete them. |
| Browser didn't open | Open the **Clip Studio** icon on your desktop, then go to http://127.0.0.1:8787 |
| A clip has no sound effect | Settings › make sure *Meme sound effects* is ticked, then press **Sound › Apply** on the clip. |
| Sound link fails | Some links are private or region-locked. Try another link or download the audio and add the file. |

Still stuck? In Clip Studio go to **Settings › Copy support info** and email it to **[YOUR SUPPORT EMAIL]**.

<details><summary>Mac and Linux (beta, unsupported)</summary>

```bash
curl -fsSL https://raw.githubusercontent.com/OlatokunboAjayi/clip-studio/main/installer/install.sh | bash
```
</details>

---

© Clip Studio. Source-available, paid software: using it requires a license. See [LICENSE](LICENSE), [Terms](legal/TERMS.md), [Privacy](legal/PRIVACY.md), [Refunds](legal/REFUND.md) and [third-party notices](clipbot/THIRD_PARTY_NOTICES.txt).
