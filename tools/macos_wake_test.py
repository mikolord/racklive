"""Simulate display sleep without touching the actual power state or reading pixels."""
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'agent'))

@unittest.skipUnless(sys.platform == 'darwin','Core Graphics')
class WakeTest(unittest.TestCase):
    def test_wake(self):
        from rlagent import maccapture as mac
        for counts,expected in [([1],0),([0,0,1],1),([0]*26,1)]:
            def active(limit,ids,count):
                count._obj.value=counts.pop(0)
                return 0
            with patch.object(mac.cg,'CGGetActiveDisplayList',active), patch.object(mac.subprocess,'run') as run, patch.object(mac.time,'sleep'):
                if len(counts)>20:
                    with self.assertRaises(RuntimeError): mac.ensure_display()
                else: mac.ensure_display()
                self.assertEqual(run.call_count,expected)
                self.assertEqual(counts,[])

if __name__ == '__main__': unittest.main()
