# ABC Geometry v2 visibility-quality report

ABC Geometry v2 is a review candidate derived from the same STEP catalog as
v1. It improves scene composition and camera selection without scaling CAD
parts or changing the fitting algorithms. V1 remains intact until explicit
approval to merge.

## Acceptance result

- 100 scenes and 170 render samples; 170/170 passed full validation.
- 70/15/15 source-disjoint train/validation/test split; no source leakage.
- Resolution counts remain 100 at 1024x1024, 50 at 2048x2048, and 20 at
  4000x5000.
- 181,654,419 valid points; the largest sample has 17,940,371 points.
- Plane, sphere, and cylinder coverage, instance-size bins, analytic residuals,
  visibility gates, and the ten-million-point requirement all pass.
- Full protocol acceptance: PASS.

## Visibility improvement

| Metric | v1 | v2 |
|---|---:|---:|
| Minimum 1024x1024 occupancy | 0.87% | 8.47% |
| Median 1024x1024 occupancy | 6.21% | 22.22% |
| Scenes below 5% occupancy | 42 | 0 |
| Minimum visible points on any object | 67 | 938 |
| Median scene-minimum object points | 5,811 | 32,394 |
| Scenes containing an object below 750 points | 29 | 0 |
| Usable target instances (at least 100 points) | 1,924 | 2,942 |
| Tiny target instances (below 100 points) | 2,698 | 2,014 |

Tiny CAD Faces remain labeled instead of being discarded. Each primitive now
records a `visibility_tier`, while every base-resolution sample records its
quality thresholds, per-object point counts, usable instances, and gate result.

## Implementation

- Difficulty-dependent aspect-ratio, compactness, size-ratio, occupancy, and
  minimum-object-point gates.
- Rotated-AABB compact grid placement for multi-part scenes.
- 64-view pilot camera search optimized lexicographically for useful object and
  primitive coverage.
- Deterministic candidate rollback/reselection, with 16 rejected candidates in
  the final plan and no incomplete manifest publication.
- One automatically selected compact high-resolution scene supplies the
  ten-million-point workload.

The generated dataset is under `data/abc_geometry_v2/`. The main report is
`data/abc_geometry_v2/report/report.md`; the visual audit is under
`data/abc_geometry_v2/comparison/`, including contact sheets for the 20 worst
scenes in each version.
