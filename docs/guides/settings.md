# Settings and Cleanup

[简体中文](../zh-CN/guides/settings.md)

[Documentation](../README.md)

Use Settings to adjust the interface, check generation tasks, and manage the space your images use.

## General settings

Let the interface language and theme follow your system, or choose your own. You can also turn off image transitions here. Changes save automatically.

Choose **Start tour** in the Getting started row to revisit connecting a service and roaming.

Choose **Check for updates** to look for a new stable release. Checks, downloads, and installation happen only when you request them; Pictide never updates automatically. Compatible portable releases offer **Download update**, then **Install and restart**. Save your edits and finish generation tasks first. Images, preferences, models, and your selected data folder are kept.

If direct installation is unavailable, open the release notes and update manually. Source deployments always update manually. The command-line equivalents are described in the [Windows](setup/windows.md#updates), [macOS](setup/macos.md#updates), and [Linux](setup/linux.md#updates) guides.

See [Roam](roam.md) to adjust exploration, or [Getting started](getting-started.md) to connect an image service.

Under **LLM API**, manage named text-service connections using API keys or ChatGPT sign-in. Under **Image API**, choose Danbooru or natural language; natural-language connections select one of your saved LLM APIs. See [setup](getting-started.md#natural-language-prompts).

## User data

Open **Settings → User data** to see the current data directory, transfer liked images and learned preferences, review or reset preferences, and manage historical image cleanup. Under **Transfer user data**, choose one or both export categories (**Liked images and prompts** or **Feedback and learned preferences**) and click **Export selected user data**. Export creates a ZIP containing only the selected data, and at least one category is required.

**Import user data** applies only categories present in the archive. Included liked images are added without duplicating existing files. Included preference state replaces the current learned preferences while preserving data outside that category. The database is backed up before import.

The transfer archive does not contain API keys, language-model tokens, image APIs, workflows, presets, canvas pools, models, libraries, or general and roam settings. Use a complete [data-directory backup](backup.md) when moving the whole installation.

## Start and stop local ComfyUI

In General settings, enable **Start and stop with Pictide**, select a saved local ComfyUI image API, then choose **Detect installation** or enter its installation folder. Review the detected Python and options under **Advanced startup settings**, then choose **Save startup settings**. Changes apply the next time Pictide starts.

If ComfyUI is already running, Pictide reuses it. Otherwise it starts the configured environment and waits for readiness. Exiting Pictide stops only the process it started; closing the browser leaves Pictide and its service running. Startup failures remain visible in settings with a log location, so you can correct the configuration.

While ComfyUI starts, the terminal shows a moving waiting bar, elapsed time, and recent startup output. The log path stays visible for troubleshooting. The waiting bar completes when the service is ready.

Configure this on the computer running Pictide using its localhost address. Remote image services keep their existing lifecycle. Pictide-installed Windows environments keep their automatic startup unless you disable this setting.

## Roam settings

Under **Settings → Roam**, configure defaults used for new roaming images:

- **Prefetch count** (default `2`, range `0–20`): images prepared ahead; `0` generates only when you request the next image.
- **History image limit** (default `20`, range `0–100000`): unliked Roam images kept before count-based cleanup (`0` disables it); respects the 24-hour unlike grace period.
- **Display time** (default `8` s, range `1–600`): per-image duration for Single-mode autoplay.
- **Candidate count** (default `10`, range `1–20`) and **Strong candidate multiplier** (default `2`, range `1–5`): candidate pool size for new tasks and the extra factor used when Strong recommendation strength is selected.
- **Max tags limit** (default `45`, range `0–1000`): caps total positive tags in Roam (`0` removes the extra cap) while keeping all pinned anchors.
- **Relaxed fallback** (default on), **Relaxation anchor threshold** (default `4`, range `2–50`), and **Target candidate pool** (default `60`, range `10–500`): relaxes strict all-anchor co-occurrence matching only when many anchors are active and the strict intersection runs out of eligible candidates, aiming to keep at least the target pool size.

## Canvas pools

Open **Canvas pools** to name a pool and add pixel widths and heights, such as `1024×1024`, `768×1024`, and `1024×768`. Save it, then select that pool under **Image API**. Several image APIs can share the same pool.

Under **Roam → Canvas size**, choose **Random canvas pool** or **Fixed API size**. Without a linked pool, Roam uses the API's fixed size. Generate offers **Canvas size** to choose a concrete pool entry or keep the API default for the whole batch. Task details show the requested pixel size for pool-generated jobs.

ComfyUI's default workflow is ready to use; custom workflows need width and height input bindings. Roam skips pool sizes that are not divisible by 8 for ComfyUI. OpenAI image services receive the exact `WIDTHxHEIGHT` request size; choose sizes your model supports. Gemini keeps its existing ratio/resolution controls. A linked pool must be detached from its image APIs before deletion.

## Task records

Open History to check generation progress, inspect failures, or cancel tasks you no longer need. Generate also lets you cancel all its tasks that have not started; tasks already running in the image service continue.

## Historical image cleanup

**User data → Image cleanup** sets how long to keep unliked images. The default is **1 day (24 hours)**; set it to `0` to turn off expiration cleanup. Liked images are excluded from automatic cleanup.

Expired images are cleaned up as you use the app. Their local image files and prompts are permanently deleted. Removing a like starts a **24-hour grace period** that protects the image from age-based and Roam-count automatic cleanup. Afterward, its original generation time determines age-based eligibility. Repeating the same withdrawal does not extend the grace period.

To keep your complete data collection, make a [backup](backup.md#backup-and-recovery) first.
