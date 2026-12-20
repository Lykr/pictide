# Roam

[简体中文](../zh-CN/guides/roam.md)

[Documentation](../README.md)

Start roaming even when you are not sure what you want to see. Pictide prepares images without asking you to write prompts. Leave feedback on what catches your eye and gradually find your direction.

## Start browsing

After [connecting an image API](getting-started.md), select it under Settings → Roam, then open Roam to begin. Move to the next image to explore. Like or dislike an image to express your preferences; click again to undo. Feedback influences future recommendations, though images already prepared may still follow the earlier direction.

Automatic prefetch prepares images ahead to reduce waiting. Set it to `0` to generate only when you request the next image. Selecting a new cloud image API turns prefetch off by default; enable it when you want it.

## Choose how to explore

Open Roam options at the top right:

- **Drift**: draw a fresh prompt combination for each image and discover more possibilities.
- **Flow**: gradually vary the current combination to follow a direction you enjoy.

To try another image with the exact same prompt as the picture you are viewing, click **Regenerate with current prompt** next to Anchors on the bottom toolbar (or press **`R`**). It pauses autoplay/scroll, keeps the pinned canvas size (or the source image's size when compatible), queues a fresh image with a random seed without re-calling the text service, and switches to the new image when ready. Regenerate does **not** trigger automatic prefetch; prefetch resumes when you navigate forward or start autoplay again.

With [natural-language prompts](getting-started.md#natural-language-prompts), Drift can vary the wording and Flow asks the text service to preserve the structure. A first conversion is needed when no compatible text exists yet.

Preference scope offers All, which explores the full vocabulary, or Liked, which draws tags from images you have liked. Standard recommendation strength is the default; try Strong to focus more on your existing preferences.

## Anchors

To keep an element from the current image, open Anchors at the bottom right, select a prompt term, or enter your own description. It carries into later roaming prompts while other elements can change. The input suggests matching tags from the selected vocabulary; click one, or use ↑ / ↓ and Enter to select it. Direct Enter still adds your full text, including custom descriptions. How closely an image follows it depends on the model.

Pinned tags use a filled style and stay in their original positions, so you can select several without chasing moving tags. When the active vocabulary includes built-in taxonomy slots (or you define custom tag types under Prompts → Tag types), Anchors groups tags visually by type with color accents. Use **Show/hide type view** (the layers icon) to switch between the grouped view and a flat tag list. Click any group header — or search a tag type in the add-anchor box — to pin a **tag type** (up to 10): each new image randomly selects one tag from that type (preferring coherent co-occurring tags, and picking a fresh tag in Flow mode).

Right-click a tag to exclude that exact term from the positive prompts in Drift and Flow, even if it was pinned or fixed by the preset. Excluded tags stay in the same list with a strike-through. Right-click again to undo. The image model determines what appears in the image.

After editing, move to the next image to continue in the new direction. Pins and exclusions are remembered between visits. Locked terms come from your [preset](prompts.md#libraries-and-presets) and can be edited on Prompts.

When many anchors are active, **Relaxed fallback** (enabled by default) relaxes the strict all-anchor co-occurrence filter so visual richness stays healthy, while **Max tags limit** (default `45`, `0` disables the extra cap) keeps total positive tags bounded without dropping pinned anchors. Adjust these under [Settings → Roam](settings.md#roam-settings).

The independent Canvas size row below the prompt terms can pin a size from the current image API's pool or pin the current image's size. Later images use that size until you clear it; clearing restores your Roam canvas setting. The current image stays visible, and the choice is remembered between visits.

## Browsing and autoplay

Turn on autoplay for relaxed browsing and adjust each image's display time in Roam options. Playback waits if generation is unfinished. Liking an image pauses on it; moving to the next resumes playback. Leaving Roam pauses playback.

Choose **Scroll** in Roam options or Settings → Roam to display a continuous strip moving from right to left. Each image retains its aspect ratio and fits fully inside the available stage, including in an installed Home Screen app. Select Slow, Normal, or Fast; playback holds on the last available image while the next is generated or loaded. Arrow keys and previous/next buttons move smoothly from the current position. Like pauses and marks that picture with a pink outline and a small heart; Next resumes continuous movement from that exact paused position, without seeking to another picture. Manually pausing keeps playback paused while browsing. Feedback and image information follow the picture covering the center; click a picture to pause and bring it into focus. **Single** retains timed one-picture playback.

Keyboard shortcuts in Roam: **← / →** browse previous/next images, **↑ / ↓** step between Disliked, Unrated, and Liked, **Space** toggles blur (also on Generate and Liked), **P** toggles autoplay, **A** toggles Anchors, **R** regenerates with the current prompt, **I** opens or closes image info, **F** toggles immersive mode (desktop and browser mode), and **?** opens the shortcuts list. On touchscreens, swipe left for newer images or right for older ones (including in Scroll); in an installed Home Screen app, swipe up/down also adjusts Like/Dislike. Swipes follow the same playback behavior as the navigation buttons. Desktop/browser immersive mode fills the screen with the image and shows a loading ring at the top left while waiting; an installed Home Screen app already runs full-bleed with auto-hiding floating controls that toggle when you tap the image (no separate immersive button). Open Anchors in a floating panel to guide the next images. Blur changes only the display; the original stays clear.

Roam remembers where you left off. Like images you want to keep; older unliked images are handled according to your [cleanup settings](settings.md).
