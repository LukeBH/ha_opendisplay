# OpenDisplay Gallery for Home Assistant

Turn your [OpenDisplay](https://www.home-assistant.io/integrations/opendisplay) e-paper screens into picture frames you manage from a Home Assistant dashboard: playlists of photos, dashboard pages and AI pictures, with true-colour previews of how each one will look on *your* screen.

<p align="center">
  <img src="docs/screenshots/ipad-1-now-showing.jpg" alt="The card on an iPad" width="68%">
  <img src="docs/screenshots/iphone-1-now-showing.jpg" alt="The card on an iPhone" width="22%">
</p>

> [!IMPORTANT]
> **A personal project, vibe-coded.** I built this with an AI coding assistant ([Claude Code](https://claude.com/claude-code)), mainly for my own use: one **Seeed 7.3" Spectra 6** colour screen. I review and test every change on that screen and with an automated test suite, but I haven't tried other screens, other setups or other people's ways of using it.
>
> You're welcome to use it, and I've written this guide so you can set it up without help. Please treat it as **use at your own risk, with no promise of support**. I read issues and pull requests, but I can't promise to answer them or fix things quickly. If it breaks, the [Troubleshooting](#troubleshooting) section is the place to start.

## Contents

- [What it does](#what-it-does)
- [Screenshots](#screenshots)
- [What you need](#what-you-need)
- [Installation](#installation)
- [Quick start](#quick-start)
- [The dashboard card](#the-dashboard-card)
- [Image settings](#image-settings)
- [Optimising photos for e-paper](#optimising-photos-for-e-paper)
- [Dashboard pages](#dashboard-pages)
- [AI images](#ai-images)
- [Schedules](#schedules)
- [Integration options](#integration-options)
- [Entities](#entities)
- [Actions](#actions-for-automations-and-scripts), [examples](#examples) and [events](#events)
- [How playback works](#how-playback-works)
- [Tips](#tips)
- [Troubleshooting](#troubleshooting)
- [Updating and removing](#updating-and-removing)
- [Development](#development)

## What it does

- **Playlists:** each screen shows one playlist. Playlists can change picture on a timer (every 5 minutes up to once a week, or manually only) and can be shuffled. Every screen can use every playlist.
- **Photos from anywhere:** anything in Home Assistant's media browser (local media, a NAS, Immich, cameras…), or **upload straight from your phone or computer**.
- **True previews:** see each picture cropped, rotated and dithered for your screen's actual colours (Spectra 6, black/white/red, and others) before it's sent.
- **Per-image settings:** crop to fill (with a crop position), fit with borders, stretch or centre, plus rotation and dithering. Each image remembers its settings.
- **Optimise for e-paper:** a tone and colour treatment that makes ordinary photos look good on colour e-paper. It sets the brightness for each photo automatically, and you can turn it on for a whole playlist in one click.
- **Dashboard pages:** show Home Assistant dashboard views on the screen, rendered fresh each time.
- **AI images:** generate pictures with any AI you've set up in Home Assistant (Google Gemini, OpenAI…). Make them one at a time, or add a prompt that paints a new picture every time it comes up. You can also restyle your own photos, for example as an Edwardian Christmas card.
- **Schedules:** for example "weekdays at 07:00 → *Morning* playlist", per screen.
- **Works with automations:** actions, entities and events for everything.

Pictures are sent with the official OpenDisplay integration (its *Upload image* action), so the Bluetooth connection, encryption and screen handling stay with it. This integration manages what to show and when.

## Screenshots

The card on an iPad (landscape) and an iPhone (portrait). The pictures are example illustrations.

| | iPad | iPhone |
|---|---|---|
| **Images:** the playlist, with the e-paper bar | <img src="docs/screenshots/ipad-2-images.jpg" width="420"> | <img src="docs/screenshots/iphone-2-images.jpg" width="180"> |
| **Photo settings:** the original next to a preview for the screen | <img src="docs/screenshots/ipad-3-photo-settings.jpg" width="420"> | <img src="docs/screenshots/iphone-3-photo-settings.jpg" width="180"> |
| **Optimise for e-paper:** sliders and automatic lift | <img src="docs/screenshots/ipad-4-optimise.jpg" width="420"> | <img src="docs/screenshots/iphone-4-optimise.jpg" width="180"> |
| **Schedule:** switch playlists at set times | <img src="docs/screenshots/ipad-5-schedule.jpg" width="420"> | <img src="docs/screenshots/iphone-5-schedule.jpg" width="180"> |

## What you need

| | |
|---|---|
| **Home Assistant** | **2026.4** or newer. |
| **OpenDisplay integration** | Your screens set up with the built-in OpenDisplay integration (**Settings → Devices & services**). **Before installing this, check that OpenDisplay's own *Upload image* action works for your screen** (Developer tools → Actions → *OpenDisplay: Upload image*). If that doesn't work, this integration can't either. |
| **Bluetooth** | Uploads need an *active* Bluetooth connection to the screen: a Bluetooth adapter on the Home Assistant machine, or an [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html) near the screen. Shelly devices' Bluetooth proxies can't do this. |
| **HACS** | To install and update it easily ([hacs.xyz](https://hacs.xyz)). |
| *Optional:* an AI | For AI images: any AI integration that can create images, for example Google Gemini or OpenAI. |
| *Optional:* a renderer app | For dashboard pages: the **Puppet** app (formerly an "add-on"; see [Dashboard pages](#dashboard-pages)). |

Nothing else needs installing: the photo processing uses libraries the OpenDisplay integration already brings.

## Installation

### With HACS (recommended)

1. In HACS, open the menu (⋮) → **Custom repositories**.
2. Add `https://github.com/LukeBH/ha_opendisplay` with type **Integration**.
3. Search HACS for **OpenDisplay Gallery** and click **Download**.
4. **Restart Home Assistant.**
5. Go to **Settings → Devices & services → Add integration** and choose **OpenDisplay Gallery**. It finds your OpenDisplay screens on its own, and picks up screens you add later.

### Manually

Copy the `custom_components/opendisplay_gallery` folder from this repository into your Home Assistant `config/custom_components/` folder, restart, and add the integration as in step 5.

## Quick start

1. **Add the card:** edit a dashboard → **Add card** → search for **OpenDisplay Gallery**. The card is registered automatically, so you don't need to add a dashboard resource.
2. **Add pictures:** open the card's **Images** tab. A playlist called *My images* is ready. Click **Upload** (or drag files onto the grid), or **Media library** to pick pictures you already have.
3. **Check the preview:** click ⚙ on a picture to see how it will look on your screen. Change the fit and crop if needed. For photos, tick **Optimise for e-paper**.
4. **Show it:** click **Show this playlist** or a picture's **Show now** button. Sending can take up to a minute or so, depending on the screen and the Bluetooth connection.
5. **Choose how often it changes:** set **Change every** on the Images tab, and turn on **Shuffle** if you like.

## The dashboard card

```yaml
type: custom:opendisplay-gallery-card
```

Every option can also be set in the card's visual editor:

| Option | Default | What it does |
|---|---|---|
| `title` | OpenDisplay Gallery | The card's heading. |
| `device_id` | *(all screens)* | Lock the card to one screen. Without it, you can switch between screens at the top of the card. |
| `show_tabs` | `true` | `false` shows only *Now showing* and its controls, for a compact card. |
| `show_battery` | `true` | Battery level next to *Now showing*. |
| `battery_entity` | *(the screen's own)* | Use a different battery sensor (needs `device_id`). |
| `upright_preview` | `true` | Previews of rotated images turn so the image is the right way up. `false` shows the screen as it hangs, with the image turned inside it. |

The card's parts:

| Tab | What you can do |
|---|---|
| **Now showing** (always visible) | A dithered preview of what's on the screen, the battery level, previous / send again / next, the playlist, pausing or resuming the timer, and upload progress and errors. |
| **Images** | Edit a playlist: **Upload**, **Media library**, **Dashboard page**, **AI image**; drag tiles to reorder; *show now*; ⚙ opens a picture's settings. The bar above the tiles shows how many photos are optimised for e-paper, with **Optimise all** / **Turn off for all**. |
| **Playlists** | Create, rename, duplicate and delete playlists, create an **AI playlist**, or start a playlist on this screen. |
| **Schedule** | Times and weekdays at which this screen switches playlist ([Schedules](#schedules)). |
| **Screen** | The screen's model, resolution and colours, and its settings: mounting rotation, dithering, refresh mode and tone compression. |

**Battery level:** the card uses the OpenDisplay integration's *Battery* sensor for the screen. The indicator turns orange at 30% and red at 15%; click it to see the sensor's history. OpenDisplay only creates that sensor for screens configured as battery or solar powered.

**Screen settings:**

- **Mounting rotation:** for a screen hung in portrait. Previews, crops and dashboard pages then follow that orientation.
- **Dithering:** how colours are mixed from the screen's inks. *Burkes* is a good default for photos; *None* keeps text sharp.
- **Refresh:** *Full* is the clearest; *Fast* is quicker on screens that support it, but can leave faint traces of the previous picture.
- **Tone compression:** squeezes the photo's range of tones into what the screen can show. Leave it on the default unless pictures look too flat or too harsh.

## Image settings

Click ⚙ on a picture to open its settings, with the original and a preview of the screen side by side. Settings belong to the picture, so they apply in every playlist and on every screen that uses it.

| Fit | What happens |
|---|---|
| **Crop to fill** (default) | Fills the screen and crops what doesn't fit. A **Crop position** slider chooses which part to keep (left–right or top–bottom, whichever way the photo is cropped). |
| **Fit with borders** | Shows the whole picture, with white borders. |
| **Stretch** | Fills the screen by stretching. |
| **Centre, no scaling** | The picture at its own size, centred. |

**Rotate image** turns one picture (for example a portrait photo on a landscape screen). **Dithering** overrides the screen's setting for this picture.

## Optimising photos for e-paper

Photos that look good on a phone often look dark and muddy on e-paper, which has only a few inks and no backlight. The e-paper look fixes this: brighter shadows and midtones, more local contrast, sharpening, and colours steered towards the screen's inks.

- **One photo:** in its settings (⚙), open **Optimise for e-paper** and tick the box. The preview updates straight away.
- **A whole playlist:** on the **Images** tab, click **Optimise all** in the bar above the tiles. Photos you've already tuned keep their settings. **Turn off for all** removes the look from every photo in the playlist. Dashboard pages are never changed.

The original files are never changed: the look is applied each time a photo is sent. A magic-wand badge on a tile shows the photo is optimised.

The treatment was tuned on a Seeed 7.3" Spectra 6 screen. It should help on other colour screens too, but I've only tested Spectra 6. The settings:

| Setting | Default | What it does |
|---|---|---|
| **Brightness lift**, *Auto* | Auto | Brightens shadows and midtones. **Auto** picks the amount from each photo's own brightness: about 2.8 for a very dark photo and close to 1 (none) for a well-exposed one. The value it picked is shown next to the slider. Untick *Auto* to set it yourself (1 = none, 4 = most). |
| **Midtones** | 0.87 | An extra midtone curve: lower is brighter, 1 = none. |
| **Local contrast** | 0.25 | Brings out detail that would otherwise merge into one colour. |
| **Sharpening** | 0.7 | Crisper edges before dithering. |
| **Yellow in highlights** | 0.62 | Takes some yellow out of pale areas, so whites and skin don't turn yellow (Spectra 6's yellow ink is strong). |
| **Red in highlights** | 0.95 | The same for red and green. |
| **Pinks & purples to red** | 0.75 | Moves burgundy, pink and purple, which the screen can't show, towards its red ink; 0 = off. |
| **Black point / White point** (under *Levels*) | 0.03 / 0.90 | Which lightness becomes black and which becomes white. |

Colour follows brightness: lifted areas get stronger colour too, so they don't look washed out. Pure white is kept just below paper white. Dithering happens afterwards, using the screen's (or the picture's) dithering setting.

**Default settings** in a photo's settings resets everything, including *Auto*.

## Dashboard pages

A playlist can hold Home Assistant dashboard views as well as pictures. Each time a page comes up, it's rendered at the screen's exact size, so it always shows the latest states. A **Dashboard** playlist that changes page every 15 minutes is created for you. With just one page in a playlist, that page is refreshed on each interval.

Home Assistant can't take screenshots itself, so a separate app renders the pages. Choose it in the [integration options](#integration-options):

| Renderer | Setup |
|---|---|
| **Puppet app** (default) | 1. Under **Settings → Apps**, open the app store's menu (⋮) → **Repositories** and add `https://github.com/balloob/home-assistant-addons`. 2. Install **Puppet**. 3. In your Home Assistant profile (**Security** tab), create a **long-lived access token** and paste it into Puppet's configuration. 4. Start Puppet. Leave *Renderer address* blank in the options. |
| **Lovelace Kindle Screensaver app** | If you already use it: pages are the numbered pages in that app's settings (`HA_SCREENSHOT_URL`, `HA_SCREENSHOT_URL_2`…). In the card you pick a page number; the size comes from that app's settings. |
| **Custom URL** | Any address that returns an image, with `{path}`, `{width}` and `{height}` placeholders. |

To add a page: **Images** tab → choose a playlist → **Dashboard page**. Pick a dashboard and view, or type the page as it appears in your browser's address bar after the host name (for example `lovelace/0`). **Preview** shows how it will look.

Tips for good-looking pages:

- **Hide the header and sidebar:** with [Kiosk Mode](https://github.com/NemesisRE/kiosk-mode) from HACS, add `?kiosk` to the page.
- **Use a high-contrast theme:** for example [Graphite](https://github.com/TilmanGriesel/graphite)'s e-ink theme. With Puppet, put `theme=Graphite E-ink Light` in *Extra Puppet options*. Puppet changes the theme of the user whose token it uses, so give Puppet its own Home Assistant user.
- **Dithering:** pages default to *None*, which keeps text and icons sharp. Change it per page with ⚙.
- **Rendering takes a few seconds** (around 10 s when Puppet's browser starts cold). If it fails, the error shows in the card, and it's retried like a failed upload.

## AI images

AI images use Home Assistant's [AI Task](https://www.home-assistant.io/integrations/ai_task/) integration, so they work with any AI you've set up that can create images. Add one under **Settings → Devices & services** (for example *Google Gemini* or *OpenAI*). You can choose your default AI under **Settings → System → AI Task**; if you have more than one, the card lets you pick.

In the **Images** tab, click **AI image**:

- **One image:** describe a picture and click **Generate**. It's made in your screen's shape. Try again until you like it, then **Add** it to a playlist (or **Add & show**). Images are saved in your media library under `opendisplay_gallery/ai`.
- **New image each time:** adds a *prompt* to the playlist instead of a picture. Every time it comes up, the AI paints a new picture. Prompts can use [templates](https://www.home-assistant.io/docs/configuration/templating/), for example `A {{ now().strftime('%B') }} garden, the weather is {{ states('weather.home') }}`. **Keep** under *Now showing* saves a favourite as a normal picture.
- **AI playlist** (Playlists tab): a new playlist with one AI prompt and its own interval.
- **Restyle with AI** (in a photo's settings): sends the photo to the AI with your instructions and saves the result as a new picture. Presets include *Edwardian Christmas*, *Watercolour*, *Travel poster*, *Pop art* and *Storybook*. This needs an AI that accepts images (Gemini and OpenAI do).

With **E-paper friendly** ticked (the default), the AI is told which inks your screen has and asked for bold colours, strong contrast and simple shapes, which look far better on e-paper than fine detail and pastel gradients.

> [!NOTE]
> Each image is one request to your AI provider, which may cost money. Bear that in mind when choosing intervals for AI prompts.

## Schedules

On the card's **Schedule** tab, add rules such as "07:00, Mon–Fri → *Morning*". At that time the screen switches to that playlist and shows its current picture. The playlist's own timer then takes over. Rules are per screen, and you can turn each one on or off. To switch playlists on other triggers (presence, sunset…), use the `set_playlist` action in an automation.

## Integration options

**Settings → Devices & services → OpenDisplay Gallery → Configure:**

| Option | What it does |
|---|---|
| **Upload folder** | Folder in your media library where pictures uploaded from the card are saved (default `opendisplay_gallery`). They also appear in Home Assistant's Media browser. |
| **Dashboard renderer** | Which app renders dashboard pages ([Dashboard pages](#dashboard-pages)). |
| **Renderer address** | Leave blank for the app's usual address. For a custom URL, use the placeholders. |
| **Extra Puppet options** | Added to every Puppet request, for example `theme=Graphite E-ink Light&wait=2000`. |

## Entities

For each screen, a companion device **"‹screen name› Gallery"** is created with:

| Entity | Purpose |
|---|---|
| `select.*_now_showing_playlist` | The playlist on the screen. Changing it shows that playlist's current picture. |
| `button.*_next_image` / `*_previous_image` / `*_refresh_image` | Playback controls. |
| `switch.*_auto_advance` | The playlist timer on or off. |
| `sensor.*_current_image` | Title of the picture on screen (attributes: playlist, position, media id, shown at). |
| `sensor.*_upload_status` | `idle` / `uploading` / `error` (attribute `error` holds the reason). |
| `sensor.*_next_image_change` | When the next timed change happens. |
| `image.*_now_showing` | A dithered preview of the screen, for a picture card. |

## Actions (for automations and scripts)

Every action is in **Developer tools → Actions**, with descriptions of each field.

| Action | Fields |
|---|---|
| `opendisplay_gallery.set_playlist` | `device_id` (one or more screens), `playlist` (name or id), `show_now` (default true) |
| `opendisplay_gallery.next_image` / `previous_image` / `refresh` | `device_id` |
| `opendisplay_gallery.set_auto_advance` | `device_id`, `enabled` |
| `opendisplay_gallery.show_image` | `device_id`, `image` (media selector), optional `fit`, `rotation`, `pause_playlist` |
| `opendisplay_gallery.add_image` | `playlist`, `image`, optional `title` |
| `opendisplay_gallery.add_dashboard_page` | `playlist`, `path` (e.g. `lovelace-home/0`, or a page number for Kindle Screensaver), optional `title` |
| `opendisplay_gallery.show_dashboard_page` | `device_id`, `path`, optional `pause_playlist` |
| `opendisplay_gallery.create_playlist` | `name`, `interval` (minutes, 0 = manual), `shuffle`; returns the new playlist's id |
| `opendisplay_gallery.generate_image` | `prompt`, optional `ai_entity_id`, `device_id` (shape it for this screen), `restyle_image` (a photo to restyle), `playlist`, `show_now`, `optimise_for_epaper` (default true), `title`; returns the new picture's `media_content_id` |
| `opendisplay_gallery.add_ai_prompt` | `playlist`, `prompt` (templates allowed), optional `title`, `ai_entity_id`, `optimise_for_epaper` |
| `opendisplay_gallery.optimise_photo` | `image`, optional `enabled` (default true), `reset` (start from the defaults), `auto_lift`, `lift` (setting a lift turns *Auto* off), `midtones`, `black_point`, `white_point`, `local_contrast`, `sharpen`, `keep_yellow`, `keep_red`, `red_shift`, `crop_x`, `crop_y` (0–1). Settings not given keep their current values. |
| `opendisplay_gallery.optimise_playlist` | `playlist`, optional `enabled` (default true), `reset` (give every photo the defaults); returns how many photos were changed |

### Examples

Switch playlist when everyone leaves:

```yaml
triggers:
  - trigger: state
    entity_id: zone.home
    to: "0"
actions:
  - action: opendisplay_gallery.set_playlist
    data:
      device_id: 0123456789abcdef
      playlist: Away
```

Show a doorbell snapshot for 10 minutes, then go back to the playlist:

```yaml
actions:
  - action: opendisplay_gallery.show_image
    data:
      device_id: 0123456789abcdef
      image:
        media_content_id: media-source://camera/camera.front_door
        media_content_type: image/jpeg
      fit: cover
      pause_playlist: true
  - delay: "00:10:00"
  - action: opendisplay_gallery.set_auto_advance
    data:
      device_id: 0123456789abcdef
      enabled: true
  - action: opendisplay_gallery.refresh
    data:
      device_id: 0123456789abcdef
```

(Use `next_image` instead of `refresh` to move on rather than putting the previous picture back.)

Paint a new picture every morning, matching the weather:

```yaml
triggers:
  - trigger: time
    at: "06:30:00"
actions:
  - action: opendisplay_gallery.generate_image
    data:
      prompt: >-
        A cheerful painting of a {{ states('weather.home') }} morning in an English village
      device_id: 0123456789abcdef
      playlist: Mornings
      show_now: true
```

To find a screen's `device_id`, open the screen's device page (**Settings → Devices & services → OpenDisplay**): it's the last part of the page's address. In the automation editor you can also pick the screen from a list.

### Events

- `opendisplay_gallery_image_shown`: `device_id`, `screen`, `title`, `media_content_id`, `playlist_id`, `item_id`
- `opendisplay_gallery_upload_failed`: the same fields plus `error`

## How playback works

- Each screen remembers its place in **every** playlist, so switching back to a playlist carries on where it left off.
- Shuffle shows every picture once per round, in a new order each round.
- If an upload fails (for example, the screen is out of Bluetooth range), the card and the `upload_status` sensor show the error. The same picture is retried after 5 minutes, up to 3 times.
- After a restart, the next change happens when it was due; screens aren't all refreshed at start-up.
- A playlist with a single picture isn't re-sent on every interval, which saves battery. A single dashboard page or AI prompt *is*, because its content changes.

## Tips

- **Battery:** every refresh uses power. Changing every hour or less often is kind to battery-powered screens.
- **Portrait frames:** set *Mounting rotation* on the **Screen** tab.
- **Accurate previews:** previews use the same processing as the real upload, with your screen's own colour palette. The screen must have connected since Home Assistant started for its size and colours to be known.
- **Where files go:** uploads are saved under `opendisplay_gallery/` in your media library (usually `/media/opendisplay_gallery`), and AI pictures under `opendisplay_gallery/ai`. Delete them in the Media browser if you no longer need them.

## Troubleshooting

**The card isn't in the card picker, or says "Custom element doesn't exist".**
Restart Home Assistant after installing, then reload the browser page. In the Home Assistant app, pull down to refresh, or clear the app's frontend cache (**Settings → Companion app → Troubleshooting**).

**After an update, the card shows "Reload this page", or something doesn't work.**
Your browser is still running the previous card. Reload the page (on a computer, a hard refresh with Ctrl+Shift+R or Cmd+Shift+R).

**"Upload failed" or the screen never changes.**
Check that OpenDisplay's own *Upload image* action works for the screen (see [What you need](#what-you-need)). Usually the screen is out of Bluetooth range, asleep, or reached only through a proxy that can't make active connections. The error is shown in the card and in the `upload_status` sensor's `error` attribute.

**The preview's colours are wrong, or it says "unknown (screen offline)".**
The screen's size and colours come from the OpenDisplay integration once the screen has connected. Wait for it to connect (or send it a picture), then reopen the card.

**Photos look dark or washed out on the screen.**
Turn on **Optimise for e-paper** (or **Optimise all**). If a photo still looks too dark or too bright, untick *Auto* next to *Brightness lift* and adjust it.

**The AI dialog says no AI is set up, or *Restyle with AI* is missing.**
Add an AI integration that can create images (see [AI images](#ai-images)). *Restyle with AI* only appears when one of them also accepts images.

**Dashboard pages fail to render.**
Check the Puppet app is running and its log has no token errors. Try the page's **Preview** button in the card; the error message there usually says what's wrong.

**Getting more detail.** Turn on debug logging under **Settings → Devices & services → OpenDisplay Gallery → ⋮ → Enable debug logging**, reproduce the problem, then turn it off to download the log. Errors are also in **Settings → System → Logs**.

If you open an issue, please include your Home Assistant and OpenDisplay Gallery versions, the screen model, and the relevant log lines. Remember the [note at the top](#opendisplay-gallery-for-home-assistant), though: I can't promise to help.

## Updating and removing

**Updating:** HACS shows new versions (for example `v0.7.0`) under **Settings → Updates**. Install the update, restart Home Assistant, then reload your browser. Settings, playlists and schedules are kept. Settings from older versions are converted automatically.

**Removing:** delete the integration under **Settings → Devices & services → OpenDisplay Gallery → ⋮ → Delete**, then remove it in HACS and restart. This deletes your playlists and settings. Uploaded and AI pictures stay in your media library until you delete them.

## Development

```bash
pip install -r requirements_test.txt
pytest
```

The integration is in `custom_components/opendisplay_gallery/` and the dashboard card is a single file, `frontend/opendisplay-gallery-card.js`, with no build step.

**Releasing:** the version number lives in three places, which must match: `manifest.json` (`version`), `const.py` (`VERSION`) and `CARD_VERSION` in the card. When a new version reaches `main`, the *Release* workflow publishes a GitHub release `vX.Y.Z`, which HACS offers as an update.

## License

[GPL-3.0](LICENSE). OpenDisplay is a separate project; this integration isn't affiliated with it or with Seeed.
