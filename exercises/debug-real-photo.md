# Debug this failure: Otsu on the handwritten letter

No answer is written down anywhere in this repository. Work it out with the app, then write your explanation in the
review table of [docs/learning.md](../docs/learning.md).

## What goes wrong

1. Start the app and open **Handwritten letter in uneven light** from the gallery.
2. Choose **Global threshold**, set **Mode** to **Otsu (automatic)**, and press **Run**.
3. The corners of the page turn black, and words near the edges disappear into them, while the middle of the page is
   clean. On the synthetic picture **Text in uneven light** the same setting gives a similar failure.

## The questions

1. Why does one cut-off for the whole page fail here, when Otsu chose it "automatically"?
2. What does Otsu assume about the histogram of a picture, and how does this photo break that assumption?
3. Which setting, or which other operation, fixes it? Predict the result before you run it, then check.
4. After your fix, what new problem appears in the paper's texture, and how would you remove it?

## Pointers, not answers

- Look at the **Histogram** of the source. How many peaks do you expect for "ink" and "paper"? How many do you see?
- With the **Pixel inspector**, read the gray level of the paper in the middle, the paper in a corner, and the ink in
  the middle. Compare the three numbers with the **Cut-off used** in **Measurements**.
- Read **What is happening?** and **On real photos** for both threshold operations.
- In the code, see what `threshold_global` and `threshold_adaptive` in
  [core/threshold.py](../backend/src/vision_lab/core/threshold.py) pass to OpenCV.
- The comparison **Global versus adaptive thresholds** under **Comparisons** measures the same failure on a synthetic
  page with a known answer.
