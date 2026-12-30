# OpenDisplay Gallery for Home Assistant

A custom integration that turns your [OpenDisplay](https://www.home-assistant.io/integrations/opendisplay) e-paper screens into a picture frame you can manage from the dashboard:

- **Now Showing**: each screen plays one of your playlists. Change it from the dashboard, an automation or a schedule.
- **Playlists**: as many as you like, shared by all screens. Each playlist can change images on a timer (5 minutes to a week, or manual only) and can be shuffled.
- **Image library**: add images from anything in Home Assistant's media browser (local media, NAS, Immich, cameras…) or **upload straight from your phone or computer**.
- **Per-image settings**: crop to fill, fit with borders, stretch or centre, plus rotation and dithering. Each image remembers its own settings.
- **True previews**: see the image fitted and dithered to *your* screen's colours (e.g. Spectra 6) before you send it.
- **AI images**: generate pictures with any AI you've set up in Home Assistant (Google Gemini, OpenAI…), one at a time or as a playlist that paints a brand-new image every time it changes. Restyle your own photos too, for example as an Edwardian Christmas card.
- **Optimise photos for e-paper**: a tone and colour treatment tuned on a Spectra 6 panel (brighter shadows, local contrast, sharpening, and colours steered towards the inks), with a live preview, plus a crop position for *Crop to fill*.
- **Dashboard pages**: show Home Assistant dashboard views on the screen, rendered fresh each time. Mix them with photos, or rotate between them in the built-in *Dashboard* playlist.
- **Schedules**: for example "weekdays at 07:00 → *Morning* playlist", set up per screen in the card.
- **Automation-friendly**: actions, entities and events for everything.

Images are sent with the official OpenDisplay integration's `opendisplay.upload_image` action, so connection, encryption and Bluetooth handling stay with the official integration.

## Requirements

- Home Assistant **2026.4** or newer.
- Your screens set up with the built-in **OpenDisplay** integration (Settings → Devices & services). Check that the official *Upload image* action works for your screen first.

## Installation (HACS)

1. In HACS, open the menu (⋮) → **Custom repositories**.
2. Add `https://github.com/LukeBH/ha_opendisplay` with type **Integration**.
3. Find **OpenDisplay Gallery** in HACS and download it.
4. Restart Home Assistant.
5. Go to **Settings → Devices & services → Add integration** and choose **OpenDisplay Gallery**.

HACS shows the release number (for example `v0.3.0`). Updates appear in Settings → Updates when a new release is published.

Manual install: copy `custom_components/opendisplay_gallery` into your `config/custom_components/` folder and restart.

## The dashboard card

The card is registered automatically; you don't need to add a resource. Edit a dashboard → **Add card** → search for **OpenDisplay Gallery**, or use YAML:

```yaml
type: custom:opendisplay-gallery-card
# Optional:
title: Kitchen frame
device_id: 0123456789abcdef   # lock the card to one screen (omit to switch between all screens)
show_tabs: true               # false = compact "now showing + controls" only
show_battery: true            # battery level next to Now Showing (default true)
upright_preview: true         # previews turn so rotated images show the right way up (default true)
battery_entity: sensor.my_battery  # optional: use a different battery sensor (only with device_id)
```

The card has:

| Area | What you can do |
|---|---|
| **Now showing** | A dithered preview of what's on the screen; battery level; previous / send again / next; choose the playlist; pause or resume rotation; upload status and errors. |
| **Images** | Edit any playlist: **Upload** (or drag files onto the grid), **Media library** browser with multi-select, **Dashboard page**, **AI image**, drag to reorder, *show now*, and per-image settings (fit, crop position, rotation, dithering, *Optimise for e-paper*, *Restyle with AI*) with a side-by-side preview. |
| **Playlists** | Create, rename, duplicate and delete playlists (including an **AI playlist**), or start one on this screen. |
| **Schedule** | Time + weekday rules that switch this screen's playlist. |
| **Screen** | Mounting rotation (for portrait frames), dithering algorithm, refresh mode and tone compression. |

**Upright previews**: when an image has its own rotation (for a screen you turn by hand for portrait photos, say), the previews turn with it, so the image shows the right way up in a frame of the matching shape. Set `upright_preview: false` to see previews exactly as the screen is hung instead, with the image turned inside the frame.

**Battery level**: the card finds the OpenDisplay integration's own *Battery* sensor for the screen. The indicator turns orange at 30% and red at 15%, and clicking it opens the sensor's history. The OpenDisplay integration only creates that sensor for screens configured as battery or solar powered. The battery voltage is also shown on the **Screen** tab if you enable the (disabled-by-default) *Battery voltage* sensor. Turn the indicator off with `show_battery: false`.

Uploaded images are saved in your media library under `opendisplay_gallery/` (configurable in the integration's options), so they also appear in HA's Media browser.

## Dashboard pages

A playlist can hold dashboard pages as well as images. Each time a page comes up, it's rendered at the screen's exact size, so it always shows the latest states. A **Dashboard** playlist is created for you, changing page every 15 minutes. With just one page in it, that page is refreshed every 15 minutes instead. Use **Change every** to set how often.

Home Assistant can't take screenshots itself, so a separate app renders the pages. Choose it under **Settings → Devices & services → OpenDisplay Gallery → Configure**:

| Renderer | Setup |
|---|---|
| **Puppet app** (default) | Add the repository `https://github.com/balloob/home-assistant-addons` in **Settings → Apps**, install **Puppet**, and paste a long-lived access token into its configuration. Then start it. Any page can then be rendered, at any size. Leave *Renderer address* blank: the app's usual address (`http://0f1cc410-puppet:10000`) is used. |
| **Lovelace Kindle Screensaver app** | Pages are the numbered pages set up in that app's settings (`HA_SCREENSHOT_URL`, `HA_SCREENSHOT_URL_2`…). In the card, you pick a page number. The size comes from that app's settings. |
| **Custom URL** | Any address that returns an image, with `{path}`, `{width}` and `{height}` placeholders. |

To add a page, open the **Images** tab, choose a playlist and click **Dashboard page**. Then pick a dashboard and view, or type the page as it appears in your browser's address bar (for example `lovelace/0`). **Preview** shows how the page will look on the screen.

Tips for good-looking pages:

- **Hide the header**: with the [Kiosk Mode](https://github.com/NemesisRE/kiosk-mode) card from HACS, add `?kiosk` to the page.
- **Theme**: an e-ink theme such as [Graphite](https://github.com/TilmanGriesel/graphite) keeps contrast high. With Puppet, put `theme=Graphite E-ink Light` in *Extra Puppet options*. Puppet changes the theme for the user whose token it uses, so give Puppet its own Home Assistant user.
- **Dithering**: pages default to *no dithering*, which keeps text and icons sharp. Change it per page with the ⚙ button on its tile.
- **Rendering takes a few seconds** (around 10 s when Puppet's browser starts cold). If rendering fails, the error shows in the card and the page is retried like an image.

## AI images

AI images use Home Assistant's own [AI Task](https://www.home-assistant.io/integrations/ai_task/) integration, so they work with **any** AI you've set up that can make images: Google Gemini, OpenAI and others. Add one under **Settings → Devices & services**, and optionally choose your default image AI under **Settings → System → AI Task**. If you have more than one, the card lets you pick.

In the **Images** tab, click **AI image**:

- **One image**: describe a picture and click **Generate**. It's made in your screen's shape. Try again until you like it, then **Add** it to a playlist (or **Add & show**). Generated images are saved in your media library under `opendisplay_gallery/ai`.
- **New image each time**: adds a *prompt* to a playlist instead of a picture. Every time that item comes up, the AI paints a brand-new image from it, so the screen never shows the same picture twice. A playlist with just one AI prompt makes a new picture on each interval. Prompts can use templates, filled in each time, for example `A {{ now().strftime('%B') }} garden, the weather is {{ states('weather.home') }}`. Use **Keep** under *Now showing* to save a favourite as a normal image.
- **AI playlist** (Playlists tab): creates a new playlist with an AI prompt and its own interval, and offers to start it straight away.
- **Restyle with AI** (in a photo's settings ⚙): sends the photo to the AI with your instructions and saves the result as a new image. Presets include *Edwardian Christmas*, *Watercolour*, *Travel poster*, *Pop art* and *Storybook*. This needs an AI that accepts images (Gemini and OpenAI do).

With **E-paper friendly** ticked (the default), the AI is told the image is for a colour e-paper screen, and which inks your screen has. It's asked for bold colours, strong contrast and simple shapes, which come out far better than fine detail and pastel gradients.

Each image is one request to your AI provider, which may cost money. Choose intervals with that in mind. If generation fails, the error shows in the card and it is retried like a failed upload.

## Optimising photos

Photos that look great on a phone often come out dark and muddy on e-paper, which has only a few inks and no backlight. In a photo's settings (⚙ on its tile), open **Optimise for e-paper** and tick the box. The preview shows the result straight away.

The treatment was worked out on a Seeed 7.3" Spectra 6 panel, and the defaults are the settings used for the "Edwardian Christmas" picture:

| Setting | Default | What it does |
|---|---|---|
| **Brightness lift** | 2.8 | Brightens shadows and midtones; 1 = none. The default suits a very dark photo; lower it for brighter ones. |
| **Midtones** | 0.87 | Extra midtone curve; lower is brighter, 1 = none. |
| **Local contrast** | 0.25 | Brings out detail that would otherwise merge on the screen. |
| **Sharpening** | 0.7 | Crisper edges before dithering. |
| **Yellow in highlights** | 0.62 | Pale areas lose some yellow, so whites and skin don't turn yellow with the panel's strong yellow ink. |
| **Red in highlights** | 0.95 | The same for red/green. |
| **Pinks & purples to red** | 0.75 | Moves burgundy, pink and purple, which the panel can't show, towards its red ink; 0 = off. |
| **Black point / White point** (Levels) | 0.03 / 0.90 | Which lightness becomes black and white. |

Colour follows brightness: areas that are lifted get stronger colour too, so they don't look washed out. Pure white is kept just below paper white. The photo is not dithered here; the screen's dithering setting does that afterwards.

**Crop position**: with *Crop to fill*, choose which part of the photo to keep (left to right, or top to bottom, whichever way the photo is cropped).

Settings are saved per photo and applied when it's sent; the original file is never changed. A magic-wand badge on the tile shows that a photo is optimised; AI prompt items have a sparkle badge. In version 0.5.0, photos had simpler brightness/contrast/saturation/sharpness sliders: photos that used them get this treatment with its default settings.

## Entities

For each screen, a companion device **"<screen name> Gallery"** is created with:

| Entity | Purpose |
|---|---|
| `select.*_now_showing_playlist` | The Now Showing playlist. Changing it shows that playlist's current image. |
| `button.*_next_image` / `*_previous_image` / `*_refresh_image` | Playback controls. |
| `switch.*_auto_advance` | Timed rotation on or off. |
| `sensor.*_current_image` | Title of the image on screen (attributes: playlist, position, media id, shown at). |
| `sensor.*_upload_status` | `idle` / `uploading` / `error` (attribute `error` holds the reason). |
| `sensor.*_next_image_change` | When the next automatic change happens. |
| `image.*_now_showing` | Dithered preview of the screen, for a picture card. |

## Actions (for automations and scripts)

| Action | Fields |
|---|---|
| `opendisplay_gallery.set_playlist` | `device_id` (one or more screens), `playlist` (name or id), `show_now` (default true) |
| `opendisplay_gallery.next_image` / `previous_image` / `refresh` | `device_id` |
| `opendisplay_gallery.set_auto_advance` | `device_id`, `enabled` |
| `opendisplay_gallery.show_image` | `device_id`, `image` (media selector), optional `fit`, `rotation`, `pause_playlist` |
| `opendisplay_gallery.add_image` | `playlist`, `image`, optional `title` |
| `opendisplay_gallery.add_dashboard_page` | `playlist`, `path` (e.g. `lovelace-home/0`, or a page number for Kindle Screensaver), optional `title` |
| `opendisplay_gallery.show_dashboard_page` | `device_id`, `path`, optional `pause_playlist` |
| `opendisplay_gallery.create_playlist` | `name`, `interval` (minutes, 0 = manual), `shuffle`; returns the new playlist id |
| `opendisplay_gallery.generate_image` | `prompt`, optional `ai_entity_id`, `device_id` (shape it for this screen), `restyle_image` (a photo to restyle), `playlist`, `show_now`, `optimise_for_epaper` (default true), `title`; returns the new image's `media_content_id` |
| `opendisplay_gallery.add_ai_prompt` | `playlist`, `prompt` (templates allowed), optional `title`, `ai_entity_id`, `optimise_for_epaper` |
| `opendisplay_gallery.optimise_photo` | `image`, optional `enabled` (default true), `reset` (start from the defaults), `lift`, `midtones`, `black_point`, `white_point`, `local_contrast`, `sharpen`, `keep_yellow`, `keep_red`, `red_shift`, `crop_x`, `crop_y` (0–1). Settings not given keep their current values. Replaces 0.5.0's `adjust_image`. |

### Examples

Switch to a different playlist when everyone leaves:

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

Show a doorbell snapshot for 10 minutes, then resume the playlist:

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

(Use `opendisplay_gallery.next_image` instead of `refresh` to move on rather than restoring the previous image.)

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

### Events

- `opendisplay_gallery_image_shown`: `device_id`, `screen`, `title`, `media_content_id`, `playlist_id`, `item_id`
- `opendisplay_gallery_upload_failed`: the same fields plus `error`

## How playback works

- Each screen remembers its position in **every** playlist, so switching back to a playlist resumes where it left off.
- Shuffle shows every image once per round, in a new random order each round.
- If an upload fails (for example, the screen is out of Bluetooth range), the card and the `upload_status` sensor show the error. The same image is retried after 5 minutes, up to 3 times.
- After a restart, the next change happens at its originally scheduled time; the integration doesn't refresh every screen at start-up.
- A playlist with a single image isn't re-sent on every interval, which saves battery. A single dashboard page *is* re-rendered and re-sent, because its content changes, and a single AI prompt makes a new image each time.

## Tips

- **Battery**: every refresh uses power. Intervals of an hour or more are kind to battery-powered screens.
- **Bluetooth range**: image uploads need an *active* Bluetooth connection. Use a local adapter or an ESPHome Bluetooth proxy; Shelly proxies can't do this.
- **Portrait frames**: set *Mounting rotation* on the **Screen** tab. Previews and crops then follow the frame's orientation.
- **Preview accuracy**: previews use the same `py-opendisplay` processing as the real upload, with your screen's measured colour palette when it's known. The screen must have been reachable since HA started for its size and colours to be known.

## Development

```bash
pip install -r requirements_test.txt
pytest
```

### Releasing a new version

The version number lives in three places, which must match:
`custom_components/opendisplay_gallery/manifest.json` (`version`),
`const.py` (`VERSION`) and the card's `CARD_VERSION`.
When a change to the manifest version reaches `main`, the *Release* workflow creates a GitHub release named `vX.Y.Z`. HACS shows that number and offers it as an update.
