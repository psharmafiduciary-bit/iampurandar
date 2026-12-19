import unittest

import numpy as np

from pause_shaper import assemble
from text_aligner import END, STANZA, Phrase


class PauseControlTests(unittest.TestCase):
    def test_exact_lead_stanza_and_tail_durations(self):
        sr = 8000
        phrases = [
            Phrase(0, 800, boundary_after=STANZA),
            Phrase(900, 1700, boundary_after=END),
        ]
        segments = [
            np.linspace(-0.2, 0.2, 800, dtype=np.float32),
            np.linspace(0.2, -0.2, 800, dtype=np.float32),
        ]

        _, timeline = assemble(
            segments,
            phrases,
            sr,
            lead_in_seconds=1.0,
            tail_seconds=1.0,
            stanza_pause_seconds=0.5,
        )

        self.assertEqual(timeline.pauses[0], (0, sr, "lead_in"))
        self.assertEqual(timeline.pauses[1][1] - timeline.pauses[1][0], sr // 2)
        self.assertEqual(timeline.pauses[-1][1] - timeline.pauses[-1][0], sr)

    def test_negative_pause_duration_is_rejected(self):
        phrases = [Phrase(0, 800, boundary_after=END)]
        segment = np.linspace(-0.2, 0.2, 800, dtype=np.float32)

        with self.assertRaisesRegex(ValueError, "Lead-in duration"):
            assemble([segment], phrases, 8000, lead_in_seconds=-0.1)
        with self.assertRaisesRegex(ValueError, "tail duration"):
            assemble([segment], phrases, 8000, tail_seconds=-0.1)
        with self.assertRaisesRegex(ValueError, "stanza pause duration"):
            assemble([segment], phrases, 8000, stanza_pause_seconds=-0.1)


if __name__ == "__main__":
    unittest.main()
