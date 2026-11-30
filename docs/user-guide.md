# Vision Lab user guide

Each section explains one part of the app: what it does, when to use it, how to use it, what you see, how it works
and where it fails. Button and label names are the ones on screen in English. To start the app, see the
[README](../README.md#quick-start).

## Contents

1. [Gallery and your own files](#1-gallery-and-your-own-files)
2. [Inspector: running an operation](#2-inspector-running-an-operation)
3. [Pixel inspector and histogram](#3-pixel-inspector-and-histogram)
4. [Pixels and colour](#4-pixels-and-colour)
5. [Filters and edges](#5-filters-and-edges)
6. [Thresholds, morphology and contours](#6-thresholds-morphology-and-contours)
7. [Perspective correction](#7-perspective-correction)
8. [Hough lines and circles](#8-hough-lines-and-circles)
9. [Keypoints and homography](#9-keypoints-and-homography)
10. [Neural networks: classification and detection](#10-neural-networks-classification-and-detection)
11. [Video explorer and motion detection](#11-video-explorer-and-motion-detection)
12. [Optical flow](#12-optical-flow)
13. [Comparisons](#13-comparisons)
14. [Results and the experiment manifest](#14-results-and-the-experiment-manifest)
15. [Command line](#15-command-line)
16. [Language](#16-language)
17. [The public demo](#17-the-public-demo)

## 1. Gallery and your own files

**What it does.** Lists the pictures and clips you can open: real photos and a traffic clip from Wikimedia Commons,
and synthetic pictures drawn by the lab's own code. You can also open a file of your own.

**When to use it.** At the start of every session, and whenever you want to try the same operation on a different
kind of picture.

**How to use it.**

1. Open the **Gallery** section.
2. Under **Real photos (no single right answer)** or **Synthetic (known answer)**, press **Open "…" in the inspector**
   on a card. Videos open in the video explorer instead.
3. To use your own file, go to **Open your own file**, press **Choose a picture or video**, then **Open in the
   inspector** (or **Open in the video explorer** for a clip).
4. To see where a sample comes from, expand **Where this sample comes from**.

**What you see.** Each card shows a preview, a title, a sentence on what the picture is good for, and its size.
Real photos credit their author and link their license and Commons file page.

![The gallery's real photos](screenshots/gallery-real.png)

**How it works.** The server checks every sample against the SHA-256 in [samples/manifest.json](../samples/manifest.json)
at start-up and refuses to start if one changed ([service/samples.py](../backend/src/vision_lab/service/samples.py)).
Real photos were imported with [tools/import_real_samples.py](../tools/import_real_samples.py), which checks each
file's license on its Commons page and strips all metadata.

**Limits.** Your files can be PNG or JPEG up to 10 MB and 4096 pixels on the longer side, or MP4 or WebM up to
25 MB and 10 seconds. The type is read from the file's first bytes, not its name, so a renamed text file is refused.

## 2. Inspector: running an operation

**What it does.** Runs a named operation on the open picture and shows the source and the result side by side,
with the numbers the operation measured and how long it took.

**When to use it.** Whenever you want to see what an operation does, change a setting and compare.

**How to use it.**

1. Open a picture from the gallery. The inspector shows it first with **No change (copy)**.
2. Under **Choose an operation**, pick one. The operations are grouped by topic.
3. Expand **What is happening?** for the explanation, including what changes **On real photos**.
4. Change the **Settings**. Each number has a slider and a box; a red message under a field explains a value that is
   out of range.
5. Press **Run**. **Cancel** stops a run that takes long; **Reset settings** restores the defaults.
6. Samples offer a one-click suggestion under the settings, for example **Threshold adaptively**.

**What you see.** The source and the result, a **Measurements** card (for example the cut-off a threshold chose,
or how far the NumPy version is from OpenCV's), a **Timing on this computer** card (median of the timed runs after a
warm-up), a histogram and **About this picture**.

![Adaptive threshold on the handwritten letter](screenshots/threshold-adaptive-letter.png)

**How it works.** The page sends the operation and its settings to the server, which validates them against the
operator's schema, decodes the picture, runs the operator on a worker thread and stores the result
([service/pipelines.py](../backend/src/vision_lab/service/pipelines.py)). The page polls until the run is finished.

**Limits.** One operation call cannot be interrupted halfway; **Cancel** takes effect at the next check. Timings
come from your computer and vary between runs.

## 3. Pixel inspector and histogram

**What it does.** Shows the exact numbers behind any pixel of the source or the result, and the distribution of
brightness in the whole picture.

**When to use it.** To check what an operation did to a specific spot, for example why a threshold turned a pixel
black.

**How to use it.**

1. Click a pixel in either picture, or focus a picture and use the arrow keys (hold Shift to move ten pixels).
2. Or type **Pixel X (from the left)** and **Pixel Y (from the top)**.
3. Choose **Read pixels from**: **Source** or **Result**. **Zoom** enlarges both pictures.

**What you see.** **Red, green, blue**, the **Stored order (blue, green, red)** OpenCV uses, **Hue, saturation,
value**, the **Gray level**, and the **Gray levels around this pixel (3 × 3)**. The histogram counts how many
pixels have each value from 0 to 255, per channel.

![The pixel inspector](screenshots/pixel-readout.png)

**How it works.** Results are stored as raw arrays, so reading one pixel does not decode the whole picture
([core/pixels.py](../backend/src/vision_lab/core/pixels.py)).

**Limits.** Values are 8-bit. A result scaled down to fit the screen still reports the full-resolution pixel.

## 4. Pixels and colour

**What it does.** Grayscale, single colour channels (blue, green, red, hue, saturation, value), resize and crop.

**When to use it.** To learn how a picture is stored, and to compare the hand-written NumPy grayscale and resize with
OpenCV's.

**How to use it.** Choose **Grayscale**, **Colour channel**, **Resize** or **Crop** under **Pixels and colour**, set
the options, then **Run**.

**What you see.** For grayscale and resize, **NumPy compared with OpenCV** reports the largest and average
difference and how many pixels differ.

![The saturation channel of the cat photo](screenshots/channel-cat.png)

**How it works.** Grayscale is a weighted sum (about 30% red, 59% green, 11% blue) in integer arithmetic. Resize
copies the nearest pixel or blends the four nearest ([core/pixels.py](../backend/src/vision_lab/core/pixels.py),
[core/resize.py](../backend/src/vision_lab/core/resize.py)).

**Limits.** Bilinear resize can differ from OpenCV by one gray level, because OpenCV uses fixed-point weights.
Hue is meaningless where a pixel is nearly gray.

## 5. Filters and edges

**What it does.** A 3 × 3 kernel written in NumPy, box, Gaussian and median blur, Sobel and Canny edges.

**When to use it.** To see how blurring trades noise for detail, and how edge detectors react to noise and texture.

**How to use it.** Under **Filters and edges**, choose an operation. For the kernel, pick a kernel and a border
rule. For Canny, set the two thresholds and the blur before edges. Then **Run**. Compare the two strawberry photos:
one at ISO 125, one at ISO 12800.

**What you see.** The filtered picture or the edge map, the kernel's weights, and the number of edge pixels.

![Canny edges on the noisy ISO 12800 strawberries](screenshots/canny-noisy-strawberries.png)

**How it works.** Each output pixel is a weighted sum of its neighbourhood; at the border a rule invents the missing
neighbours ([core/convolution.py](../backend/src/vision_lab/core/convolution.py)). Canny measures the gradient, thins
edges to one pixel and keeps weak edges only where they connect to strong ones
([core/filters.py](../backend/src/vision_lab/core/filters.py)).

**Limits.** Thresholds that suit a clean picture find thousands of edges in noise and texture; raise them and blur
first on photos.

## 6. Thresholds, morphology and contours

**What it does.** Turns a picture into black and white with one cut-off or a cut-off per pixel, cleans the result
with morphology, and finds and measures the outlines of shapes.

**When to use it.** To separate objects or ink from the background, and to count and measure regions.

**How to use it.** Under **Regions and shapes**, choose **Global threshold** (try **Mode** Otsu), **Adaptive
threshold**, **Morphology** or **Contours**, then **Run**. Open the handwritten letter and compare global with
adaptive.

**What you see.** The black-and-white result and, for contours, a table of shapes with area, perimeter, bounding box
and centre.

![Otsu's global threshold fails on the vignetted letter](screenshots/threshold-global-letter.png)

**How it works.** Otsu chooses the cut-off that best splits the histogram into two groups; the adaptive threshold
compares each pixel with the mean of its block ([core/threshold.py](../backend/src/vision_lab/core/threshold.py),
[core/morphology.py](../backend/src/vision_lab/core/morphology.py), [core/contours.py](../backend/src/vision_lab/core/contours.py)).

**Limits.** One cut-off fails when the lighting changes across the picture. On photos, contours also outline
shadows, reflections and texture, and touching objects merge.

## 7. Perspective correction

**What it does.** Maps four corners of a tilted flat object onto an upright rectangle.

**When to use it.** To straighten a photographed page, card or board.

**How to use it.** Open **Chessboards on easels** and press **Straighten the left board**, or choose **Perspective
correction** and set the four corners (fractions of the picture's width and height) and the real width-to-height
ratio.

**What you see.** The straightened object and the 3 × 3 homography matrix that did it. The chessboard's squares come
out square.

![The left chessboard straightened](screenshots/perspective-chess.png)

**How it works.** The four corner pairs determine a homography; OpenCV computes it and warps the picture
([core/geometry.py](../backend/src/vision_lab/core/geometry.py)).

**Limits.** The corners alone cannot tell the object's true proportions, so set the ratio. Corners placed by eye are
off by a few pixels, and lens distortion bends straight edges.

## 8. Hough lines and circles

**What it does.** Finds straight line segments and circles by letting edge pixels vote.

**When to use it.** To find lanes, shelf edges, page borders, coins or wheels.

**How to use it.** Under **Lines and circles (Hough)**, choose **Hough lines** or **Hough circles**, then **Run**. Open
the arcade for lines and the coins for circles (**Find the coins as circles**). Set **Draw the segments on** to **the
edge map (what voted)** to see where the votes came from.

**What you see.** The segments or circles drawn over the picture; the number found; for lines, how many are near
horizontal, near vertical or at other angles; for circles, their centres and radii.

![Hough lines on the arcade](screenshots/hough-lines-arcade.png)

**How it works.** Canny finds edge pixels; each votes for every line (angle and distance) or circle centre that could
pass through it, and shapes with enough votes win ([core/hough.py](../backend/src/vision_lab/core/hough.py)).

**Limits.** Texture votes too: with the default circle settings the gravel photo yields 726 "circles". Coins seen at an
angle are ellipses, so circles land on parts of them.

![Hough circles on overlapping coins](screenshots/hough-circles-coins.png)

## 9. Keypoints and homography

**What it does.** Finds corner-like keypoints in a picture and in a second view of it, pairs them up, and recovers the
transform between the views, with or without RANSAC.

**When to use it.** To learn how panoramas, document scanners and shelf or parking-lot overlays align pictures, and
why they need robust fitting.

**How to use it.** Under **Keypoints and matching**, choose **Keypoints and homography**. Set how the second view
differs (**Rotate B**, **Scale B**, **Tilt B**, brightness, noise), how strict the **Ratio test threshold** is, how many
**Wrong pairs to add**, and the **Fitting method**. Press **Run**. On the brick wall, **Match keypoints, with wrong pairs
added** shows a repeating pattern with 100 wrong pairs.

**What you see.** Top: A and B with the pairs, green when they fit the estimate and red when they don't, the true
outline in blue and the estimated one in yellow. Bottom: A warped onto B and blended, and their difference (black
where they agree). The numbers include keypoints, pairs before and after the ratio test, inliers, the **Corner error
against the true answer (px)**, both matrices and the hand-written DLT compared with OpenCV.

![Keypoints on the brick wall with 100 wrong pairs](screenshots/keypoints-brick.png)

**How it works.** B is made from A with a known homography, so the error can be measured. ORB finds and describes
keypoints, brute-force Hamming matching with Lowe's ratio test pairs them, and `cv2.findHomography` fits the matrix.
The four-point direct linear transform is written by hand in NumPy
([core/homography.py](../backend/src/vision_lab/core/homography.py)).

**Limits.** The second view is generated, so there is no parallax or real lighting change. Pictures with few
keypoints (flat synthetic shapes) give few pairs, and when wrong pairs outnumber right ones RANSAC fails too.

## 10. Neural networks: classification and detection

**What it does.** Runs two small pretrained networks on the CPU: MobileNetV2 names the main subject among 1000
classes, and YOLOX-Nano finds and labels objects with boxes.

**When to use it.** To see every step between a picture and a network's answer: preprocessing, raw scores, softmax,
confidence and non-maximum suppression.

**How to use it.**

1. Download the models once: `python tools/download_models.py` (the container already has them).
2. Open the cat and press **Classify the picture**, or open **Motorway by day** and press **Detect objects**.
3. For detection, move the **Confidence threshold** and **IoU threshold for NMS** sliders and **Run** again. Set **Show**
   to **the letterboxed picture the network sees** to see the network's input.

**What you see.** For classification: the picture the network sees (the centre crop), a table of each preprocessing
step with the centre pixel's values, the five best classes with their logits and probabilities, and the time for each
stage. For detection: every box above the confidence threshold on the left and the boxes NMS keeps on the right, a
table of detections, and whether the hand-written NMS keeps the same boxes as OpenCV's.

![Classification of the cat](screenshots/classify-cat.png)

![Object detection on the motorway](screenshots/detect-motorway.png)

**How it works.** The classifier's input is RGB, 224 × 224, scaled to 0 to 1 and normalised with the ImageNet mean
and standard deviation; softmax turns its logits into probabilities. The detector's input is letterboxed to
416 × 416; it scores 3549 grid cells, and NMS removes overlapping boxes of the same class
([core/nn.py](../backend/src/vision_lab/core/nn.py), [core/catalog_neural.py](../backend/src/vision_lab/core/catalog_neural.py)).
Model files are checked against [models/register.json](../models/register.json) before use.

**Limits.** Without the models the lesson answers "This lesson needs a model that has not been downloaded yet" with
the command to run. The classifier always names one of its 1000 classes, even for a letter or a texture. Small,
distant objects are often missed, and round road signs can be taken for stop signs.

## 11. Video explorer and motion detection

**What it does.** Steps through a short clip frame by frame, and finds what moves by subtracting a learned background.

**When to use it.** To learn how video is a sequence of pictures, and how counting and tracking apps find moving
objects.

**How to use it.**

1. Open **Motorway traffic (video)** or a moving-disc clip from the gallery. The video explorer opens.
2. Choose **Motion detection**, set **Keep every Nth frame**, **Memory (frames)** and **Sensitivity threshold**, then
   **Run**.
3. Use **Previous frame**, **Next frame**, **Play** or the **Frame timeline**. **Show every frame as a table** lists
   the numbers of every frame.

**What you see.** The source frame and the result frame with moving pixels tinted red and the largest moving blob's
centre marked. Timing separates the processing speed from the clip's frame rate.

![Motion detection on the motorway clip](screenshots/video-motion-motorway.png)

**How it works.** MOG2 learns what each pixel usually looks like; pixels that differ are foreground. Opening removes
specks and the centre of the largest blob is tracked ([core/video.py](../backend/src/vision_lab/core/video.py)).

**Limits.** At most 90 frames are kept, so long clips need a larger N. An object that stops is slowly absorbed into
the background. Compression flicker and swaying trees appear as specks.

## 12. Optical flow

**What it does.** Measures how far things moved between frames: by following strong corners (Lucas–Kanade) or for
every pixel (Farnebäck).

**When to use it.** To estimate speed and direction of motion, and to see the brightness-constancy assumption break.

**How to use it.** Open the motorway clip, choose **Optical flow: tracked points (Lucas–Kanade)** or **Optical flow:
every pixel (Farnebäck)** and **Run**. To see the assumption fail, set **Exposure change (%)** to -40 and **Change
exposure at source frame** to 60, run Lucas–Kanade again and step to that frame.

**What you see.** Lucas–Kanade: green trails behind tracked points, and per frame the points tracked and lost, the
median movement and the matching error. Farnebäck: colour shows direction and brightness shows speed, on a fixed
scale.

![Tracked points on the motorway](screenshots/flow-lk-motorway.png)

![Dense flow on the motorway](screenshots/flow-farneback-motorway.png)

**How it works.** Both methods assume a point keeps its brightness as it moves. Lucas–Kanade solves for the shift that
best explains how a small patch changed, over an image pyramid; Farnebäck fits a quadratic to every neighbourhood in
both frames and compares the fits ([core/flow.py](../backend/src/vision_lab/core/flow.py)).

**Limits.** Measured on the motorway clip, a 40% exposure drop raises Lucas–Kanade's matching error from 2.4 to 26 and
loses 91 of 137 points; Farnebäck barely reacts to such a global change but can be fooled by uneven ones. Flat road has
no texture, so its flow is filled in from the surroundings.

## 13. Comparisons

**What it does.** Re-runs six measured experiments on synthetic scenes with known answers: edge detection under
noise, global against adaptive thresholds, NumPy against OpenCV kernels and resizing, perspective shape, and motion
tracking of an object that stops.

**When to use it.** To see an algorithm's accuracy as numbers, not only as a picture.

**How to use it.** Open **Comparisons**, press **Run the experiment** on a card, and **Download the results as JSON**
to keep them.

**What you see.** Tables of precision, recall and agreement, pictures of the cases, and what to look for.

![The edge-detection comparison](screenshots/comparisons-edges.png)

**How it works.** Each suite draws its scenes with a seed, runs the same operators and scores them against the drawn
truth ([analysis/evaluation.py](../backend/src/vision_lab/analysis/evaluation.py)).

**Limits.** Only one comparison runs at a time. Synthetic scenes are cleaner than photos.

## 14. Results and the experiment manifest

**What it does.** Lists your recent runs, lets you reopen or delete them, and downloads a manifest for each.

**When to use it.** To go back to an earlier result, or to record exactly what produced it.

**How to use it.** Open **Results**. Press **Open** to bring a run back with its settings, **Manifest** to download its
record, or the delete button and then **Confirm delete**.

**What you see.** A table of runs with operation, input, status and speed. The manifest is JSON: the input's SHA-256 and
size, the operation and settings, the software versions, the timings and a digest of the output.

![The results table](screenshots/results.png)

**How it works.** Results live in a temporary folder on the server, tied to a cookie in this browser
([service/store.py](../backend/src/vision_lab/service/store.py), [service/manifest.py](../backend/src/vision_lab/service/manifest.py)).

**Limits.** Up to 12 results are kept per browser, each for 30 minutes after its last use, and all of them disappear
when the server stops. The manifest records the input's hash, not the input.

## 15. Command line

**What it does.** Runs any operation on a file without a browser, with the same validation, limits and manifest as the
server.

**When to use it.** For scripts, batch runs, and checking a result without the interface.

**How to use it.**

```powershell
vision-lab run --op hough_lines --in samples/arcade-lines.jpg --out lines.png --manifest run.json
vision-lab run --op flow_lucas_kanade --in samples/motorway-clip.mp4 --out flow-frames --param every_nth=3
vision-lab operators            # every operation and its settings, as JSON
vision-lab --lang es --help     # help in Spanish
```

**What you see.** A PNG (or, for a video, a folder of PNG frames and `frames.json`), and JSON on standard output.
Errors are `{"error": {"code", "params"}}` on standard error with exit status 1, or 2 for bad usage.

**How it works.** [cli.py](../backend/src/vision_lab/cli.py) builds a throwaway store and calls the same pipeline the
server uses ([service/local.py](../backend/src/vision_lab/service/local.py)).

**Limits.** An existing output is never replaced without `--overwrite`.

## 16. Language

**What it does.** Switches every label, explanation and message between English and Spanish.

**How to use it.** Choose **Language** at the top right. The choice is remembered in this browser.

![The gallery in Spanish](screenshots/gallery-es.png)

**How it works.** All text lives in [public/vision-lab.model.json](../public/vision-lab.model.json), with the same
keys in both languages; a copy is built into the page in case the file cannot be loaded.

**Limits.** The Spanish text has not been reviewed by a native speaker. Class names from the models (for example
"tiger cat") are in English.

## 17. The public demo

**What it does.** When the lab runs as a public demo, every page shows "Public demo. Don't upload private images.
Files are deleted after processing."

**When to use it.** To try the lab without installing anything, with the bundled samples or with files that are not
private.

**What you see.** The banner, and messages when you start runs too quickly ("too many runs from your address") or the
server is busy.

**How it works.** See [deploy.md](deploy.md#what-demo-mode-does).

**Limits.** Files are deleted within 30 minutes; nothing you do is kept.
