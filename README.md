<p align="center"><img src="installer/clip.png" width="96" alt="Clip Studio"></p>

# Clip Studio

**Drop one long video. Get captioned 9:16 clips with any sound, posted for you.**

Clip Studio runs on your own computer. It finds the moments people can't scroll past, cuts them into vertical clips with bold word-by-word captions, adds any sound you want (Brazilian phonk, sped-up, drill, your own audio), and posts to TikTok, Instagram, YouTube Shorts and X.

---

## Install in one line

**Windows** — press `Win + R`, type `powershell`, press Enter, paste this and press Enter:

```powershell
irm https://raw.githubusercontent.com/OlatokunboAjayi/clip-studio/main/installer/install.ps1 | iex
```

**Mac** — open **Terminal** (Cmd + Space, type Terminal), paste this and press Enter:

```bash
curl -fsSL https://raw.githubusercontent.com/OlatokunboAjayi/clip-studio/main/installer/install.sh | bash
```

That's it. About 2 minutes on normal internet. Clip Studio opens in your browser, and a **Clip Studio** icon lands on your desktop for next time.

<details><summary><b>Prefer a download?</b></summary>

1. Download **[ClipStudio.zip](https://github.com/OlatokunboAjayi/clip-studio/releases/latest/download/ClipStudio.zip)** and unzip it.
2. Windows: double-click **Install Clip Studio (Windows).bat** (click *Run* if Windows asks).
   Mac: right-click **Install Clip Studio (Mac).command** › **Open** › **Open** (first time only).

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
| **Lifetime** | $500 once | Unlimited, forever |
| **Starter** | $300 once | 40 a month |
| **Unlimited** | $100 a month | Unlimited while active (add it to Starter) |

Buy at **[YOUR GUMROAD LINK]**. One license works on up to 3 of your own computers.

---

## What you need
- Windows 10/11 or macOS 12+
- 8 GB memory, about 2 GB free space
- Internet for the install, sound search and posting

## Troubleshooting
| Problem | Fix |
|---|---|
| Install says *Network hiccup* | It retries by itself. On very slow Wi-Fi it can take 15 minutes. Run it again if it stops. |
| Windows: "Windows protected your PC" | Click **More info** › **Run anyway**. |
| Mac: "can't be opened" | Right-click the file › **Open** › **Open**. |
| Browser didn't open | Open the **Clip Studio** icon on your desktop, then go to http://127.0.0.1:8787 |
| A clip has no sound effect | Settings › make sure *Meme sound effects* is ticked, then press **Sound › Apply** on the clip. |
| Sound link fails | Some links are private or region-locked. Try another link or download the audio and add the file. |

Still stuck? Email **[YOUR SUPPORT EMAIL]** with a screenshot.

---

© Clip Studio. Paid software: using it requires a license. See the plans above.
