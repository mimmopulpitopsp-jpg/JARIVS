import unittest

import numpy as np

from core.audio_devices import (
    PCM16Resampler,
    _name_similarity,
    output_frame_wall_time,
)


class PCM16ResamplerTests(unittest.TestCase):
    def test_downsampling_keeps_continuity_across_callback_chunks(self):
        source = np.arange(44100, dtype=np.int16)

        whole = PCM16Resampler(44100, 16000).process(source)
        chunked_resampler = PCM16Resampler(44100, 16000)
        chunked = np.concatenate([
            chunked_resampler.process(source[start:start + 257])
            for start in range(0, source.size, 257)
        ])

        np.testing.assert_array_equal(chunked, whole)
        self.assertEqual(whole.size, 16000)

    def test_upsampling_keeps_continuity_across_audio_batches(self):
        source = np.arange(24000, dtype=np.int16)

        whole = PCM16Resampler(24000, 44100).process(source)
        chunked_resampler = PCM16Resampler(24000, 44100)
        chunked = np.concatenate([
            chunked_resampler.process(source[start:start + 193])
            for start in range(0, source.size, 193)
        ])

        np.testing.assert_array_equal(chunked, whole)
        self.assertEqual(whole.size, 44099)

    def test_device_name_match_survives_localized_driver_rename(self):
        self.assertGreater(
            _name_similarity(
                "Microfono (Realtek(R) Audio)",
                "Microfono (Realtek HD Audio Mic input)",
            ),
            0.9,
        )
        self.assertGreater(
            _name_similarity(
                "Altoparlanti (Realtek(R) Audio)",
                "Speakers (Realtek HD Audio output)",
            ),
            _name_similarity(
                "Altoparlanti (Realtek(R) Audio)",
                "Realtek Digital Output (Realtek(R) Audio)",
            ),
        )

    def test_viseme_start_uses_dac_time_and_offset_within_callback(self):
        at = output_frame_wall_time(
            wall_now=1000.0,
            stream_now=17.5,
            dac_time=17.55,
            frame_offset=441,
            sample_rate=44100,
        )

        self.assertAlmostEqual(at, 1000.06)


if __name__ == "__main__":
    unittest.main()
