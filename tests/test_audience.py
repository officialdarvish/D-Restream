import unittest
from unittest.mock import patch
from audience import parse_channel,public_links,measure
class AudienceTests(unittest.TestCase):
    def test_links(self):
        self.assertEqual(parse_channel("https://youtu.be/abcdefghijk"),("youtube","abcdefghijk"))
        self.assertEqual(parse_channel("https://www.twitch.tv/SomeUser"),("twitch","someuser"))
        self.assertEqual(parse_channel("https://kick.com/test-user"),("kick","test-user"))
        for raw in ("http://localhost/abc","https://www.youtube.com.evil.example/watch?v=abcdefghijk","https://user@twitch.tv/test","https://twitch.tv:443/test","https://www.youtube.com/@channel"):
            with self.assertRaises(ValueError):parse_channel(raw)
        self.assertIn("parent=example.com",public_links("twitch","someuser","example.com")[1])
    @patch("audience.read_api")
    def test_counts(self,mock):
        mock.return_value={"items":[{"liveStreamingDetails":{"actualStartTime":"time","concurrentViewers":"123"}}]}
        self.assertEqual(measure("youtube","abcdefghijk",{"youtube_key":"test"})["viewers"],123)
        mock.return_value={"data":[]}
        self.assertEqual(measure("twitch","someuser",{"twitch_client":"id","twitch_token":"token"})["state"],"offline")
        mock.return_value={"data":[{"stream":{"is_live":True,"viewer_count":0}}]}
        self.assertIsNone(measure("kick","someuser",{"kick_token":"token"})["viewers"])
        self.assertEqual(measure("youtube","abcdefghijk",{})["state"],"unconfigured")
