import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('protocol', Path(__file__).resolve().parents[1] / 'software/dot4studio/protocol.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

class ProtocolChecks(unittest.TestCase):
    def test_known_results(self):
        self.assertEqual(p.dot4([1,2,3,4],[5,6,7,8]),70)
        self.assertEqual(p.dot4([-1,2,-3,4],[5,-6,7,-8]),-70)
        self.assertEqual(p.dot4([-1,1,127,-128],[-2,3,2,-1]),387)
    def test_signed_boundaries(self):
        self.assertEqual(p.dot4([-128]*4,[-128]*4),65536)
        self.assertEqual(p.dot4([-128]*4,[127]*4),-65024)
    def test_lane_packing(self):
        self.assertEqual(p.packed([1,2,3,4]),0x04030201)
        self.assertEqual(p.packed([-128,-1,0,127]),0x7F00FF80)
    def test_directed_range(self):
        for a,b in p.directed_vectors():
            self.assertEqual(len(a),4)
            self.assertEqual(len(b),4)
            self.assertTrue(p.RESULT_MIN <= p.dot4(a,b) <= p.RESULT_MAX)

if __name__ == '__main__': unittest.main()
