import hashlib
import unittest
import c17_pcm_window as g


class Compare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref=hashlib.shake_256(b"c17 synthetic camera-free replay").digest(26*g.RATE*g.FRAME)
    def test_exact_aligned_after_independent_capture_offsets(self):
        a=self.ref
        q=g.fold([a,a[55*g.FRAME:],bytes(173*g.FRAME)+a])
        self.assertTrue(q["all_equal"])
        self.assertEqual(len({x["evaluated_sha256"] for x in q["arms"]}),1)
    def test_missing_trailing_guard(self):
        a=self.ref
        with self.assertRaisesRegex(RuntimeError,"lacks warm-up"):
            g.fold([a,a[:(g.ANCHOR+g.CHECK)*g.FRAME],a])
    def test_bit_flip_after_stamp_is_reported(self):
        a=self.ref
        b=bytearray(a)
        b[(g.ANCHOR+g.STAMP+37)*g.FRAME+3]^=1
        r=g.fold([a,b,a])
        self.assertFalse(r["all_equal"])
        self.assertEqual(r["arms"][1]["first_differing_frame"],g.WARM+g.STAMP+37)
    def test_nonunique_stamp_rejected(self):
        a=self.ref
        stamp=a[g.ANCHOR*g.FRAME:(g.ANCHOR+g.STAMP)*g.FRAME]
        with self.assertRaisesRegex(RuntimeError,"no unique"):
            g.fold([a,a+stamp,a])
    def test_unmatched_start_rejected(self):
        a=self.ref
        with self.assertRaisesRegex(RuntimeError,"no unique"):
            g.fold([a,a[(g.MAX_SHIFT+1)*g.FRAME:],a])


if __name__=="__main__":unittest.main()
