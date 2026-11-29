"""CGAL may reorder input, but output IDs must still refer to original points."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
from evaluate import pred_surface_distances


class CgalWrapperTests(unittest.TestCase):
    @unittest.skipUnless((ROOT/'build-native/Release/cgal_primitive_fit.exe').is_file(), 'optional CGAL binary unavailable')
    def test_original_indices_and_geometric_support(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            points = []
            for y in range(20):
                for x in range(20):
                    # Interleaved parallel planes make a lost permutation visible.
                    points.extend([[x*.02, y*.02, 0.], [2+x*.02, y*.02, 2.]])
            points = np.asarray(points)
            np.savetxt(folder/'points.txt', points)
            command = [str(ROOT/'build-native/Release/cgal_primitive_fit.exe'), '--input', str(folder/'points.txt'),
                       '--output-prefix', str(folder/'out'), '--distance', '0.001', '--cluster-distance', '0.08',
                       '--min-points', '100', '--seed', '42', '--threads', '1', '--repair-invalid-normals']
            subprocess.run(command, capture_output=True, check=True, timeout=30)
            models = json.loads((folder/'out_primitives.json').read_text())['models']
            with (folder/'out_labels.csv').open(newline='') as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual([int(row['point_index']) for row in rows], list(range(len(points))))
            labels = np.asarray([int(row['primitive_id']) for row in rows])
            self.assertGreaterEqual(np.count_nonzero(labels >= 0), .95*len(points))
            for i, model in enumerate(models):
                support = points[labels == i]
                self.assertEqual(len(support), model['points'])
                distances = pred_surface_distances(support, model['type'], model['coefficients'])
                self.assertLessEqual(float(distances.max()), .001001)


if __name__ == '__main__':
    unittest.main()
