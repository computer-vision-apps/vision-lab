# Exercises

Five algorithms from the lab to write yourself, and one failure on a real photo to debug. Each exercise is a function
with a docstring that says what to compute, plus a test file that checks it, often against OpenCV. There are no
solutions in this repository. The app has its own versions of some of these functions: write yours first, then compare.

| Exercise | File | What you write |
|---|---|---|
| 1 | [convolve.py](convolve.py) | a 3 × 3 convolution with reflect padding |
| 2 | [iou.py](iou.py) | intersection over union of two boxes |
| 3 | [nms.py](nms.py) | greedy non-maximum suppression |
| 4 | [four_point.py](four_point.py) | the homography from four point pairs (direct linear transform) |
| 5 | [otsu.py](otsu.py) | Otsu's threshold from a histogram |
| Debugging | [debug-real-photo.md](debug-real-photo.md) | why Otsu fails on the handwritten letter |

## Run the checks

From the repository root, after the [quick start](../README.md#quick-start):

```powershell
.venv\Scripts\python -m pytest exercises -m exercise                         # all exercises
.venv\Scripts\python -m pytest exercises -m exercise -k iou                  # one exercise
```

Every test fails until you write its function (each stub raises `NotImplementedError`). Without `-m exercise` the
tests are skipped, and the app's own checks (`npm run check`, CI) never collect this folder.

The background for each exercise is in [docs/learning.md](../docs/learning.md): section 1 for convolution, 4 for Otsu
and thresholds, 5 for the homography, and 8 for IoU and NMS.
