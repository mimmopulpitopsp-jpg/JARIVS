import unittest
from unittest.mock import patch, Mock
from actions import video_player as video, youtube_video as yt


class Playback(unittest.TestCase):
    @patch("webbrowser.open", return_value=True)
    @patch("actions.browser_control._registry.has", return_value=False)
    @patch.object(yt, "_scrape_first_video_url")
    def test_direct_and_browser_without_display(self, search, active, opened):
        url = "https://youtu.be/abCD1234_-x?t=62"
        for result in (yt.youtube_video({"url": url}),
                       video.video_player({"source": url.removeprefix("https://"), "where": "browser"})):
            self.assertIn("verified=false", result)
        search.assert_not_called()
        opened.assert_called_with(url, new=2)

    @patch("webbrowser.open", return_value=False)
    @patch("actions.browser_control._registry.has", return_value=False)
    def test_browser_refuses(self, active, opened):
        result = yt.youtube_video({"query": "https://youtube.com/watch?v=abCD1234_-x"})
        self.assertIn("failed", result)

    @patch("webbrowser.open", return_value=True)
    @patch.object(video, "_find_youtube_video", return_value="")
    def test_search_only(self, find, opened):
        result = yt.youtube_video({"query": "mare & vento"})
        self.assertIn("kind=search", result)
        self.assertIn("mare+%26+vento", opened.call_args.args[0])

    @patch.object(yt.requests, "get")
    def test_skip_ad_and_short(self, get):
        get.return_value = Mock(text=(
            '{"videoId":"aaaaaaaaaaa"} /shorts/bbbbbbbbbbb '
            '{"videoRenderer":{"videoId":"bbbbbbbbbbb"}} '
            '{"videoRenderer": {"videoId": "ccccccccccc"}}'))
        self.assertEqual(yt._scrape_first_video_url("mare"),
                         "https://www.youtube.com/watch?v=ccccccccccc")
