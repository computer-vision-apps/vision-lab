# Learning notes

Each section explains one idea with numbers you can check by hand, says where to see it in the app, links to the code
that does it, and ends with questions to check yourself. The [exercises](../exercises/README.md) ask you to write five of
these algorithms yourself. Record what you can explain in your own words in the table at the end.

## Contents

1. [Pixels, kernels and borders](#1-pixels-kernels-and-borders)
2. [Reading a pixel](#2-reading-a-pixel)
3. [Frames and frame rate](#3-frames-and-frame-rate)
4. [Measuring against a known answer](#4-measuring-against-a-known-answer)
5. [Keypoints, matching and homography](#5-keypoints-matching-and-homography)
6. [Optical flow](#6-optical-flow)
7. [Hough transforms](#7-hough-transforms)
8. [Neural-network inference](#8-neural-network-inference)
9. [The whole request path](#9-the-whole-request-path)
10. [Your own review](#10-your-own-review)

## 1. Pixels, kernels and borders

A picture is a grid of numbers, and every classical operation here is arithmetic you can check by hand. That is why the
lab starts with filters and thresholds: you can say what a pixel should become and test it.

**Colour order.** OpenCV stores a pixel as blue, green, red. In the pixel inspector, "Red, green, blue" and "Stored
order" show the same three numbers reversed.

**Grayscale is a weighted sum.** `gray = (9798·R + 19235·G + 3735·B + 16384) >> 15`, weights about 0.299, 0.587 and
0.114. Pure red gives 76, pure green 150, pure blue 29. The NumPy version
([`to_gray`](../backend/src/vision_lab/core/pixels.py)) is identical to `cv2.cvtColor` on every pixel of all 11 real
photos ([evidence/lessons.md](evidence/lessons.md)). An earlier version used older 14-bit constants and disagreed on
about 0.25% of pixels by one level: the constants are part of the library version.

**A kernel is a recipe for a weighted sum.** On the patch `[[10,20,30],[40,50,60],[70,80,90]]` the 3 × 3 box blur's
corner pixel depends on the rule for the neighbours that do not exist
([`correlate3x3`](../backend/src/vision_lab/core/convolution.py)):

| Border rule | Corner pixel | Why |
|---|---|---|
| zeros | 13 | missing neighbours count as 0: (0+0+0+0+10+20+0+40+50) / 9 |
| repeat the edge | 23 | missing neighbours copy the nearest edge pixel |
| mirror, repeating the edge | 23 | the same as above for a corner |
| mirror, skipping the edge (OpenCV's default) | 37 | index −1 mirrors to index 1 |

**Correlation is not convolution.** `cv2.filter2D` does not flip the kernel; true convolution does. They differ only for
asymmetric kernels such as Sobel.

**Interpolation invents pixels.** A two-pixel ramp `[0, 100]` enlarged to four pixels becomes `[0, 25, 75, 100]` with
bilinear interpolation. On the real photos the NumPy bilinear resize is at most one gray level from OpenCV's, which
uses fixed-point weights.

*Check yourself:* predict the corner pixel for the sharpen kernel on that patch with zero borders, then check it in the
app. Why does the box blur's kernel sum to 1 but Sobel's to 0, and what does each do to a flat area?

## 2. Reading a pixel

Click a picture or use the arrow keys. The readout shows the colour in three orders, the gray level and the 3 × 3 gray
neighbourhood: exactly the window a kernel multiplies. Hue runs 0 to 179 in OpenCV, so 120° green is 60.

*Check yourself:* pick a pixel on a Sobel result and on its source. Which neighbourhood values explain the bright result?

## 3. Frames and frame rate

A video is a sequence of pictures. Keeping one frame in N saves time and storage and can miss fast events. The clip's
frame rate (25 fps for the motorway clip) belongs to the file; the processing speed is how fast this computer worked.
On the motorway clip, Lucas–Kanade processed 641 frames per second and Farnebäck 46, against a 25 fps clip
([evidence/lessons.md](evidence/lessons.md)): the two numbers answer different questions.

**Background subtraction (MOG2)** learns what each pixel usually looks like and flags what differs
([`MotionProcessor`](../backend/src/vision_lab/core/video.py)). Its memory counts the frames it is shown, so keeping
every 2nd frame doubles the time it remembers.

*Check yourself:* why can a 25 fps clip be processed at 641 fps, and why would that number mean nothing for a live
camera?

## 4. Measuring against a known answer

Each comparison renders a scene whose right answer is known, runs the lab's code and scores it. A found edge pixel is
correct when it lies within 2 pixels of a true edge: precision = correct ÷ found, recall = true edges found ÷ all true
edges, IoU = overlap ÷ union. A rate with a zero denominator is reported as "n/a", never as 0 or 1.

Measured failures you can reproduce under **Comparisons**:

1. **Noise creates false edges.** Canny without blurring: precision 0.98 at noise 6 but 0.13 at noise 12, with recall
   still 1.0. Blurring first keeps precision at 1.0 through noise 18. Recall alone hides a collapse in precision.
2. **One threshold cannot handle uneven light.** Under uneven light a fixed cut-off scores IoU 0.44 and Otsu 0.39;
   adaptive thresholds stay at 0.9998 to 0.9999.
3. **A wrong border rule is a large error.** Sharpen with zero borders against OpenCV's mirror rule differs by up to
   131 gray levels; with matching rules the difference is 0.
4. **Four corners do not determine proportions.** A 4:3 card straightened from its corners alone comes out 1.718 wide
   to high; supplying the true ratio gives 1.329.
5. **A tracker forgets what stops.** With a 15-frame memory, a disc that stands still is found in 1 of 40 still frames;
   with 200, in 11.

*Check yourself:* for failure 1, state the hypothesis, the experiment, the metric and what you would change.

## 5. Keypoints, matching and homography

**The idea.** To align two pictures of a flat scene, find points that are easy to recognise in both, pair them up, and
fit the 3 × 3 matrix (a homography) that maps one picture onto the other.

**Keypoints and descriptors.** ORB finds corner-like points and describes each by 256 yes-or-no brightness comparisons
around it. Two descriptors are compared by Hamming distance, the number of bits that differ. With 8 bits for brevity:
`10110010` against `10011010` differ in 2 bits, so the distance is 2.

**The ratio test.** For each point in A, take its best and second-best match in B. If the best distance is 30 and the
second 50, the ratio is 0.6, below 0.75: the match is distinctive, keep it. If they are 40 and 45, the ratio is 0.89:
two candidates look alike (typical of bricks or chess squares), so drop it.

**Four points give a homography.** Each pair (x, y) → (u, v) gives two linear equations in the nine entries of H; four
pairs give eight, enough for H up to scale. The direct linear transform solves them with an SVD. Worked example: the
unit square (0,0), (1,0), (1,1), (0,1) onto the trapezoid (0,0), (4,0), (3,2), (1,2) gives

```text
H = [[4, 2, 0],
     [0, 4, 0],
     [0, 1, 1]]
```

Check (1, 1): H·(1, 1, 1) = (6, 4, 2), and dividing by the last number gives (3, 2). The square's centre (0.5, 0.5)
lands at (2, 1.33), not at (2, 1): perspective squeezes the far half. The lab's hand-written version normalises the
coordinates first (Hartley) and reproduces the four points to about 1e-12 px; OpenCV's `getPerspectiveTransform`, which
solves in raw pixel coordinates, is off by up to 1e-4 px on a 1280 px picture. Both agree within 0.001 px.

**Why RANSAC.** Least squares lets every pair pull on the answer, so a few wrong pairs drag it far away. RANSAC fits
four random pairs at a time and keeps the fit that most pairs agree with. With half the pairs wrong, the chance that
four random pairs are all right is 0.5⁴ = 1/16, so for 99% confidence it needs log(0.01) / log(1 − 1/16) ≈ 72 draws;
with 80% right pairs, about 9. Measured on the real photos with 200 wrong pairs added: RANSAC's corner error stays at or
below 3.3 px while least squares is off by 306 to 671 px ([evidence/lessons.md](evidence/lessons.md)).

**Where it fails.** When wrong pairs outnumber right ones (the synthetic card has only 39 good pairs), RANSAC fails too:
1,026 px of corner error with 200 wrong pairs.

**Code:** [`orb_matches`, `add_outliers`, `estimate`, `dlt_homography`, `virtual_view`, `corner_error`](../backend/src/vision_lab/core/homography.py).

*Check yourself:* why does the ratio test throw away more pairs on the brick wall than on the cat? Why must the four
points in a DLT not have three on one line?

## 6. Optical flow

**The idea.** Brightness constancy: a point keeps its brightness as it moves. If the brightness at a pixel changes
between frames, motion explains it.

**One dimension.** If brightness rises by 10 levels per pixel to the right (Ix = 10) and the pixel got 25 levels darker
between frames (It = −25), the pattern moved u = −It / Ix = 2.5 px to the right.

**Lucas–Kanade in two dimensions.** One pixel gives one equation, Ix·u + Iy·v + It = 0, for two unknowns. So it assumes a
small window moves as one piece and solves the equations of all its pixels by least squares. With the window sums
ΣIx² = 200, ΣIxIy = 0, ΣIy² = 100, ΣIxIt = −500 and ΣIyIt = 100, the system

```text
[200   0] [u]   [ 500]
[  0 100] [v] = [-100]
```

gives u = 2.5 px and v = −1 px. A window on a flat wall has ΣIx² ≈ ΣIy² ≈ 0 and no solution: that is why Shi–Tomasi
picks corners, where both sums are large. The pyramid repeats this on smaller copies so motions larger than the window
can be found.

**When it breaks.** If the camera's exposure drops 40%, a pixel of brightness 100 becomes 60: It = −40 everywhere. With
Ix = 10 that reads as 4 px of motion that never happened. Measured on the motorway clip: at the exposure drop
Lucas–Kanade's median matching error rose from 2.45 to 26.1 and it lost 91 of its 137 points in one frame. Farnebäck fits
a quadratic polynomial to every neighbourhood and compares the shapes of the fits, which a global change of gain hardly
alters; its flow barely moved ([evidence/lessons.md](evidence/lessons.md)).

**Code:** [`LucasKanadeProcessor`, `FarnebackProcessor`, `relit`, `flow_to_color`](../backend/src/vision_lab/core/flow.py).

*Check yourself:* why does a white car on a white road give poor tracks? What would an uneven lighting change, such as
a moving shadow on a plain road, do to Farnebäck?

## 7. Hough transforms

**The idea.** Instead of tracing a line, let every edge pixel vote for every line that could pass through it; lines with
many votes win.

**Voting.** A line is described by an angle θ and a distance ρ from the origin: ρ = x·cos θ + y·sin θ. Take the edge
pixels (2, 2) and (4, 4), which lie on y = x. At θ = 135°, both give ρ = 0: they vote for the same line, which gets two
votes. At θ = 45°, they give ρ = 2.83 and 5.66: different lines, one vote each. "Votes needed" is how many edge pixels
must agree. Circles work the same way, with centres instead of lines; OpenCV's gradient method votes only along each
edge pixel's gradient direction.

**When it breaks.** Texture is full of edge pixels that line up by chance. Measured with the default settings: the
gravel photo gives 2 line segments but 726 "circles"; the arcade gives 137 segments
([evidence/lessons.md](evidence/lessons.md)). Coins at an angle are ellipses, so circles land on parts of them.

**Code:** [`hough_lines`, `hough_circles`](../backend/src/vision_lab/core/hough.py).

*Check yourself:* why does blurring before Canny reduce false lines? Why do circles need a radius range?

## 8. Neural-network inference

**Preprocessing as numbers.** MobileNetV2 expects 1 × 3 × 224 × 224 floats in RGB order. A pixel stored as BGR is
reordered to RGB, say (193, 189, 199); divided by 255 it is (0.7569, 0.7412, 0.7804); subtracting the ImageNet mean
(0.485, 0.456, 0.406) and dividing by the standard deviation (0.229, 0.224, 0.225) gives (1.1872, 1.2731, 1.6640).
Finally the array is reordered from height × width × channel to channel × height × width.

**From scores to probabilities.** The network returns 1000 raw scores (logits). Softmax exponentiates and normalises
them: logits (2.0, 1.0, 0.1) become probabilities (0.659, 0.242, 0.099), which add up to 1. Subtracting the largest
logit first keeps exp from overflowing for logits like 1000. Measured: the cat photo comes out "tiger cat" at 64%, the
strawberry photos "strawberry" at 90% and 99.6%, and the chessboards "crossword puzzle" at 81%: the network always names
one of its classes.

**Letterboxing.** YOLOX-Nano expects 416 × 416. A 1280 × 720 photo is scaled by 416 / 1280 = 0.325 to 416 × 234 and
placed top-left; the remaining 182 rows are gray (114). Boxes are divided by 0.325 to return to the photo's pixels.
YOLOX keeps BGR order and the 0 to 255 range.

**Boxes, IoU and NMS.** The network scores every cell of three grids, 52² + 26² + 13² = 3549 candidates; a box's
confidence is objectness × class probability. IoU measures overlap: boxes (0,0)–(10,10) and (5,0)–(15,10) overlap by
50 of the 150 pixels they cover together, IoU = 0.333. Non-maximum suppression keeps the best box and drops others of
the same class that overlap it by more than the threshold: with boxes A (0,0)–(10,10) at 0.9, B (2,0)–(12,10) at 0.8 and
C far away at 0.7, IoU(A, B) = 0.667 > 0.45, so B goes and A and C stay. The hand-written NMS kept exactly the boxes
OpenCV's `NMSBoxes` kept on every photo.

**Code:** [`classifier_input`, `softmax`, `top_k`, `letterbox`, `detector_input`, `yolox_decode`, `iou`, `nms`, `nms_opencv`](../backend/src/vision_lab/core/nn.py);
the operators in [catalog_neural.py](../backend/src/vision_lab/core/catalog_neural.py); model files in
[models.py](../backend/src/vision_lab/models.py).

*Check yourself:* what happens to the classifier's answer if you forget the BGR-to-RGB swap? Why does NMS run per class?

## 9. The whole request path

You understand the app when you can draw the path of "Run" (browser → middleware → admission → store → worker → files →
polling), say which layer refuses a 20 GB upload and why that happens before decoding, explain why the server sends codes
rather than sentences, and fix one of the measured failures by changing a setting and predicting the result before
running it.

*Debug exercise:* upload a PNG whose header claims 100,000 × 100,000 pixels (the test fixture `png_with_header` builds
one). Where is it refused, and what does the browser show? A second debugging exercise on a real photo is in
[exercises/debug-real-photo.md](../exercises/debug-real-photo.md).

## 10. Your own review

| Date | Topic | In my own words | Debugged without help? |
|---|---|---|---|
| | | | |
