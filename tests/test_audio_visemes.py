import unittest

import numpy as np

from main import _pcm_visemes


class AudioVisemeTests(unittest.TestCase):
    def test_short_output_chunk_still_produces_a_mouth_frame(self):
        samples_per_hop = 480
        time_axis = np.arange(samples_per_hop) / 24000
        samples = (
            12000 * np.sin(2 * np.pi * 700 * time_axis)
            + 4000 * np.sin(2 * np.pi * 300 * time_axis)
        ).astype(np.int16)

        frames = _pcm_visemes(samples)

        self.assertEqual(len(frames), 1)
        self.assertGreater(frames[0][0], 0.0)
        self.assertGreater(frames[0][1], 0.0)


if __name__ == "__main__":
    unittest.main()
